from concurrent.futures import ThreadPoolExecutor
import io
import json
import sqlite3
from threading import Barrier
import time
import zipfile

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import account_export, auth, jobs
from app.main import app as local_app


def test_account_workspace_is_separate_and_rejects_unassigned_data(monkeypatch, tmp_path):
    legacy = tmp_path / "legacy"
    account = tmp_path / "account"
    monkeypatch.setenv("MDK_LOCAL_ACCOUNT", "1")
    monkeypatch.setenv("MDK_DATA_DIR", str(legacy))
    monkeypatch.setenv("MDK_ACCOUNT_DATA_DIR", str(account))
    assert jobs.account_data_dir() == account
    with pytest.raises(RuntimeError, match="authenticated account"):
        jobs.data_dir()
    account.mkdir()
    (account / "jobs.sqlite3").touch()
    with pytest.raises(RuntimeError, match="unassigned"):
        auth.claim_owner("first")
    monkeypatch.setenv("MDK_ACCOUNT_DATA_DIR", str(legacy / "account"))
    with pytest.raises(RuntimeError, match="separate"):
        jobs.account_data_dir()


def test_account_api_requires_sign_in_and_checks_origin(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_LOCAL_ACCOUNT", "1")
    monkeypatch.setenv("MDK_ACCOUNT_SECRET", "test-only-signing-key-with-at-least-32-characters")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path / "legacy"))
    monkeypatch.setenv("MDK_ACCOUNT_DATA_DIR", str(tmp_path / "account"))
    subject = ["first"]

    class IdentityProvider:
        async def authorize_access_token(self, request):
            return {"userinfo": {"sub": subject[0], "name": "Test user", "exp": int(time.time()) + 600}}

    class FakeOAuth:
        def __init__(self):
            self.keycloak = IdentityProvider()

        def register(self, **kwargs):
            pass

    monkeypatch.setattr(auth, "OAuth", FakeOAuth)
    app = FastAPI()
    auth.configure_account(app)

    @app.get("/api/projects")
    def projects():
        return {"ok": True}

    @app.post("/api/projects")
    def create_project():
        return {"ok": True}

    with TestClient(app, base_url=auth.ORIGIN, client=("127.0.0.1", 50000)) as first:
        assert first.get("/api/projects").status_code == 401
        assert first.get("/api/account/job-quota").status_code == 401
        assert first.get("/api/account/dashboard").status_code == 401
        assert first.get("/api/account/comparisons/missing").status_code == 401
        assert first.get("/auth/account", follow_redirects=False).headers["location"] == auth.ORIGIN
        assert first.get("/auth/callback", follow_redirects=False).status_code == 303
        assert first.get("/api/projects").status_code == 200
        account = first.get("/auth/account")
        assert account.status_code == 200
        assert account.headers["cache-control"] == "no-store"
        assert "Compound comparisons" in account.text
        assert first.get("/auth/profile", follow_redirects=False).headers["location"] == f"{auth.ISSUER}/account/"
        assert first.post("/api/projects", headers={"Origin": "http://example.test"}).status_code == 403
        assert first.post("/auth/logout", follow_redirects=False).status_code == 303
        assert first.get("/api/projects").status_code == 401

    subject[0] = "second"
    with TestClient(app, base_url=auth.ORIGIN, client=("127.0.0.1", 50001)) as second:
        assert second.get("/auth/callback", follow_redirects=False).status_code == 303
        assert second.get("/api/projects").status_code == 200
    assert not (tmp_path / "legacy").exists()


def test_public_account_mode_requires_https_origin_and_secure_session(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_LOCAL_ACCOUNT", "1")
    monkeypatch.setenv("MDK_PUBLIC_ORIGIN", "https://dock.example")
    monkeypatch.setenv("MDK_ACCOUNT_SECRET", "test-only-signing-key-with-at-least-32-characters")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path / "legacy"))
    monkeypatch.setenv("MDK_ACCOUNT_DATA_DIR", str(tmp_path / "account"))
    registration = {}

    class IdentityProvider:
        async def authorize_access_token(self, request):
            return {"userinfo": {"sub": "first", "exp": int(time.time()) + 600}}

    class FakeOAuth:
        def __init__(self):
            self.keycloak = IdentityProvider()

        def register(self, **kwargs):
            registration.update(kwargs)

    monkeypatch.setattr(auth, "OAuth", FakeOAuth)
    app = FastAPI()
    auth.configure_account(app)

    @app.post("/api/example")
    def example():
        return {"ok": True}

    with TestClient(app, base_url="https://dock.example", client=("203.0.113.8", 50000)) as client:
        assert registration["server_metadata_url"] == "https://dock.example/realms/mdk-local/.well-known/openid-configuration"
        assert client.get("/api/example").status_code == 401
        response = client.get("/auth/callback", follow_redirects=False)
        assert response.status_code == 303
        assert response.headers["location"] == "https://dock.example"
        assert "secure" in response.headers["set-cookie"].lower()
        assert client.post("/api/example").status_code == 403
        assert client.post("/api/example", headers={"Origin": "https://evil.example"}).status_code == 403
        assert client.post("/api/example", headers={"Origin": "https://dock.example"}).status_code == 200
        assert client.get("/auth/profile", follow_redirects=False).headers["location"] == (
            "https://dock.example/realms/mdk-local/account/"
        )
        assert client.post("/auth/logout", headers={"Origin": "null"}, follow_redirects=False).status_code == 403
        assert client.post("/auth/logout", headers={"Origin": "https://evil.example"}, follow_redirects=False).status_code == 403
        assert client.post("/auth/logout", headers={"Origin": "https://dock.example"}, follow_redirects=False).status_code == 303
        assert client.get("/api/auth/session").json() == {"authenticated": False}
        assert client.get("/api/example", headers={"Host": "evil.example"}).status_code == 400
        assert client.get("http://dock.example/").status_code == 403


@pytest.mark.parametrize("origin", [
    "http://dock.example", "https://dock.example/path", "https://user@dock.example",
    "https://dock.example?query=1", "https://dock.example/", "https://dock.example:443",
    "https://dock.example:65536", "",
])
def test_public_account_mode_rejects_invalid_origins(monkeypatch, tmp_path, origin):
    monkeypatch.setenv("MDK_LOCAL_ACCOUNT", "1")
    monkeypatch.setenv("MDK_PUBLIC_ORIGIN", origin)
    monkeypatch.setenv("MDK_ACCOUNT_SECRET", "test-only-signing-key-with-at-least-32-characters")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path / "legacy"))
    monkeypatch.setenv("MDK_ACCOUNT_DATA_DIR", str(tmp_path / "account"))
    with pytest.raises(RuntimeError, match="MDK_PUBLIC_ORIGIN"):
        auth.configure_account(FastAPI())


def test_public_origin_cannot_disable_account_mode(monkeypatch):
    monkeypatch.delenv("MDK_LOCAL_ACCOUNT", raising=False)
    monkeypatch.setenv("MDK_PUBLIC_ORIGIN", "https://dock.example")
    with pytest.raises(RuntimeError, match="MDK_PUBLIC_ORIGIN"):
        auth.account_mode()


def test_public_identity_outage_has_appropriate_error(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_LOCAL_ACCOUNT", "1")
    monkeypatch.setenv("MDK_PUBLIC_ORIGIN", "https://dock.example")
    monkeypatch.setenv("MDK_ACCOUNT_SECRET", "test-only-signing-key-with-at-least-32-characters")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path / "legacy"))
    monkeypatch.setenv("MDK_ACCOUNT_DATA_DIR", str(tmp_path / "account"))

    class IdentityProvider:
        async def authorize_redirect(self, request, redirect_uri):
            raise httpx.ConnectError("unavailable")

    class FakeOAuth:
        def __init__(self):
            self.keycloak = IdentityProvider()

        def register(self, **kwargs):
            pass

    monkeypatch.setattr(auth, "OAuth", FakeOAuth)
    app = FastAPI()
    auth.configure_account(app)
    with TestClient(app, base_url="https://dock.example") as client:
        response = client.get("/auth/login")
        assert response.status_code == 503
        assert response.json()["detail"] == "Identity service unavailable. Please try again."


@pytest.mark.parametrize(
    ("email", "verified", "status"),
    [(None, True, 403), (" ", True, 403), ("user@example.test", None, 403),
     ("user@example.test", False, 403), ("user@example.test", "true", 403),
     ("user@example.test", True, 303)],
)
def test_required_email_verification_before_workspace_creation(monkeypatch, tmp_path, email, verified, status):
    monkeypatch.setenv("MDK_LOCAL_ACCOUNT", "1")
    monkeypatch.setenv("MDK_PUBLIC_ORIGIN", "https://dock.example")
    monkeypatch.setenv("MDK_REQUIRE_VERIFIED_EMAIL", "1")
    monkeypatch.setenv("MDK_ACCOUNT_SECRET", "test-only-signing-key-with-at-least-32-characters")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path / "legacy"))
    monkeypatch.setenv("MDK_ACCOUNT_DATA_DIR", str(tmp_path / "account"))

    class IdentityProvider:
        async def authorize_access_token(self, request):
            return {"userinfo": {"sub": "first", "email": email, "email_verified": verified,
                                 "exp": int(time.time()) + 600}}

    class FakeOAuth:
        def __init__(self):
            self.keycloak = IdentityProvider()

        def register(self, **kwargs):
            pass

    monkeypatch.setattr(auth, "OAuth", FakeOAuth)
    app = FastAPI()
    auth.configure_account(app)
    with TestClient(app, base_url="https://dock.example") as client:
        assert client.get("/auth/callback", follow_redirects=False).status_code == status
    assert (tmp_path / "account" / "account.sqlite3").exists() == (status == 303)


def test_invalid_email_verification_setting_fails_closed(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_LOCAL_ACCOUNT", "1")
    monkeypatch.setenv("MDK_REQUIRE_VERIFIED_EMAIL", "true")
    monkeypatch.setenv("MDK_ACCOUNT_SECRET", "test-only-signing-key-with-at-least-32-characters")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path / "legacy"))
    monkeypatch.setenv("MDK_ACCOUNT_DATA_DIR", str(tmp_path / "account"))
    with pytest.raises(RuntimeError, match="MDK_REQUIRE_VERIFIED_EMAIL"):
        auth.configure_account(FastAPI())


def test_accounts_have_separate_project_workspaces(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_LOCAL_ACCOUNT", "1")
    monkeypatch.setenv("MDK_ACCOUNT_SECRET", "test-only-signing-key-with-at-least-32-characters")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path / "legacy"))
    monkeypatch.setenv("MDK_ACCOUNT_DATA_DIR", str(tmp_path / "account"))
    subject = ["first"]

    class IdentityProvider:
        async def authorize_access_token(self, request):
            return {"userinfo": {"sub": subject[0], "name": "Test user", "exp": int(time.time()) + 600}}

    class FakeOAuth:
        def __init__(self):
            self.keycloak = IdentityProvider()

        def register(self, **kwargs):
            pass

    monkeypatch.setattr(auth, "OAuth", FakeOAuth)
    app = FastAPI()
    auth.configure_account(app)

    @app.get("/api/projects")
    def projects():
        return jobs.list_projects()

    @app.post("/api/projects")
    def create_project():
        return jobs.create_project("Private project")

    with TestClient(app, base_url=auth.ORIGIN, client=("127.0.0.1", 50000)) as first:
        assert first.get("/auth/callback", follow_redirects=False).status_code == 303
        project_id = first.post("/api/projects").json()["id"]
        subject[0] = "second"
        with TestClient(app, base_url=auth.ORIGIN, client=("127.0.0.1", 50001)) as second:
            assert second.get("/auth/callback", follow_redirects=False).status_code == 303
            assert project_id not in {p["id"] for p in second.get("/api/projects").json()}
            second_id = second.post("/api/projects").json()["id"]
        assert project_id in {p["id"] for p in first.get("/api/projects").json()}
        assert second_id not in {p["id"] for p in first.get("/api/projects").json()}


@pytest.fixture
def account_clients(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_LOCAL_ACCOUNT", "1")
    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    monkeypatch.setenv("MDK_ACCOUNT_SECRET", "test-only-signing-key-with-at-least-32-characters")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path / "legacy"))
    monkeypatch.setenv("MDK_ACCOUNT_DATA_DIR", str(tmp_path / "account"))
    subject = ["first"]

    class IdentityProvider:
        async def authorize_access_token(self, request):
            return {"userinfo": {"sub": subject[0], "name": "Test user", "exp": int(time.time()) + 600}}

    class FakeOAuth:
        def __init__(self):
            self.keycloak = IdentityProvider()

        def register(self, **kwargs):
            pass

    monkeypatch.setattr(auth, "OAuth", FakeOAuth)
    assert auth.claim_owner("first")
    with jobs.account_workspace("owner"):
        existing_project = jobs.create_project("Existing project")["id"]
        target_id = jobs.create_custom_target("Private", "receptor", "mol2", "ligand", "sdf", "prepared", None)
    app = FastAPI()
    auth.configure_account(app)
    app.include_router(local_app.router)
    with TestClient(app, base_url=auth.ORIGIN, client=("127.0.0.1", 50000)) as first:
        assert first.get("/auth/callback", follow_redirects=False).status_code == 303
        subject[0] = "second"
        with TestClient(app, base_url=auth.ORIGIN, client=("127.0.0.1", 50001)) as second:
            assert second.get("/auth/callback", follow_redirects=False).status_code == 303
            yield first, second, existing_project, target_id, tmp_path


def test_existing_workspace_and_api_data_are_isolated(account_clients):
    first, second, project_id, target_id, _ = account_clients
    assert first.get(f"/api/projects/{project_id}").status_code == 200
    assert second.get(f"/api/projects/{project_id}").status_code == 404
    assert first.get(f"/api/targets/{target_id}/input/receptor").text == "receptor"
    assert second.get(f"/api/targets/{target_id}/input/receptor").status_code == 404
    response = first.post("/api/docking/jobs", json={"compound": {"name": "ethanol", "smiles": "CCO"}})
    assert response.status_code == 202
    job_id = response.json()["id"]
    assert first.get(f"/api/docking/jobs/{job_id}").status_code == 200
    assert second.get(f"/api/docking/jobs/{job_id}").status_code == 404


def test_account_dashboard_saves_comparisons_and_isolates_history(account_clients, monkeypatch):
    first, second, project_id, target_id, _ = account_clients
    payload = {"compounds": [{"name": "ethanol", "smiles": "CCO"}]}
    response = first.post("/api/analysis", json=payload)
    assert response.status_code == 200
    assert first.post("/api/analysis", json={"compounds": [{"name": "bad", "smiles": "invalid"}]}).status_code == 422
    assert second.post("/api/analysis", json={"compounds": [{"name": "propane", "smiles": "CCC"}]}).status_code == 200
    job = first.post("/api/docking/jobs", json={"compound": payload["compounds"][0]}).json()
    with jobs.account_workspace("owner"):
        jobs.finish_job(job["id"], result={"score": -3.2, "pose_sdf": "pose"})
        assert jobs.save_compounds(project_id, payload["compounds"])

    dashboard = first.get("/api/account/dashboard")
    assert dashboard.status_code == 200
    assert dashboard.headers["cache-control"] == "no-store"
    data = dashboard.json()
    assert data["storage_bytes"] > 0
    assert data["storage_target_bytes"] == 1_024_000_000
    assert data["storage_target_remaining_bytes"] == max(0, 1_024_000_000 - data["storage_bytes"])
    assert {target["id"] for target in data["targets"]} == {target_id}
    assert project_id in {project["id"] for project in data["projects"]}
    assert data["docking_jobs"][0]["id"] == job["id"]
    assert data["docking_jobs"][0]["score"] == -3.2
    assert data["docking_jobs"][0]["has_pose"] is True
    assert len(data["comparisons"]) == 1
    comparison_id = data["comparisons"][0]["id"]
    saved = first.get(f"/api/account/comparisons/{comparison_id}")
    assert saved.status_code == 200
    assert saved.headers["cache-control"] == "no-store"
    assert saved.json() == response.json()

    monkeypatch.delenv("MDK_ENABLE_LOCAL_JOBS")
    assert first.get("/api/account/dashboard").json()["docking_enabled"] is False
    assert first.get(f"/api/account/docking-jobs/{job['id']}").json()["result"]["score"] == -3.2
    assert first.get(f"/api/account/projects/{project_id}/compounds").json()["compounds"] == payload["compounds"]
    assert first.get(f"/api/account/targets/{target_id}/receptor").text == "receptor"
    assert second.get(f"/api/account/docking-jobs/{job['id']}").status_code == 404
    assert second.get(f"/api/account/projects/{project_id}/compounds").status_code == 404
    assert second.get(f"/api/account/targets/{target_id}/receptor").status_code == 404
    assert first.get(f"/api/account/targets/{target_id}/invalid").status_code == 404

    other = second.get("/api/account/dashboard").json()
    assert other["docking_jobs"] == []
    assert other["targets"] == []
    assert comparison_id not in {item["id"] for item in other["comparisons"]}
    assert second.get(f"/api/account/comparisons/{comparison_id}").status_code == 404
    assert first.get(f"/api/account/comparisons/{other['comparisons'][0]['id']}").status_code == 404


def test_account_saves_and_exports_admet_results(account_clients, monkeypatch):
    first, second, _, _, _ = account_clients
    from app import admet
    from app import main

    endpoint = {"id": "test", "name": "Test", "category": "Test", "task_type": "regression",
                "units": "unit", "species": "human", "url": "https://example.org"}
    monkeypatch.setattr(admet, "predict", lambda smiles: ([endpoint], [{"test": 0.5} for _ in smiles]))
    original_version = main.version
    monkeypatch.setattr(main, "version", lambda name: "test" if name == "admet-ai" else original_version(name))
    response = first.post("/api/analysis", json={
        "compounds": [{"name": "ethanol", "smiles": "CCO"}], "include_admet": True,
    })
    assert response.status_code == 200
    comparison_id = first.get("/api/account/dashboard").json()["comparisons"][0]["id"]
    saved = first.get(f"/api/account/comparisons/{comparison_id}").json()
    assert saved == response.json()
    assert saved["results"][0]["admet_predictions"] == {"test": 0.5}
    assert second.get(f"/api/account/comparisons/{comparison_id}").status_code == 404
    export = first.get("/api/account/export")
    with zipfile.ZipFile(io.BytesIO(export.content)) as archive:
        path = next(name for name in archive.namelist() if name.startswith("comparisons/"))
        assert json.loads(archive.read(path))["result"] == saved


def test_account_storage_excludes_shared_data_and_rejects_symlinks(monkeypatch, tmp_path):
    root = tmp_path / "account"
    monkeypatch.setenv("MDK_LOCAL_ACCOUNT", "1")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path / "legacy"))
    monkeypatch.setenv("MDK_ACCOUNT_DATA_DIR", str(root))
    (root / "jobs" / "job").mkdir(parents=True)
    (root / "jobs" / "job" / "pose.sd").write_bytes(b"123")
    (root / "jobs.sqlite3").write_bytes(b"12")
    (root / "account.sqlite3").write_bytes(b"x" * 100)
    (root / "users" / ("a" * 64)).mkdir(parents=True)
    (root / "users" / ("a" * 64) / "jobs.sqlite3").write_bytes(b"x" * 200)
    with jobs.account_workspace("owner"):
        assert jobs.account_storage_bytes() == 5
        (root / "jobs" / "link").symlink_to(root / "users", target_is_directory=True)
        with pytest.raises(RuntimeError, match="symbolic links"):
            jobs.account_storage_bytes()
    with jobs.account_workspace("a" * 64):
        assert jobs.account_storage_bytes() == 200


def test_account_storage_limit_rejects_new_jobs(account_clients, monkeypatch):
    first, _, _, _, _ = account_clients
    monkeypatch.setenv("MDK_ACCOUNT_STORAGE_LIMIT_BYTES", "100")
    monkeypatch.setattr(jobs, "account_storage_bytes", lambda: 100)
    response = first.post("/api/projects/default/docking/jobs", json={
        "compounds": [{"name": "ethanol", "smiles": "CCO"}],
    })
    assert response.status_code == 507
    assert "storage limit" in response.json()["detail"]


@pytest.mark.parametrize(("used", "remaining"), [
    (0, 1_024_000_000),
    (1_023_999_999, 1),
    (1_024_000_000, 0),
    (1_024_000_001, 0),
])
def test_account_storage_target_remaining_is_an_estimate(account_clients, monkeypatch, used, remaining):
    first, _, _, _, _ = account_clients
    monkeypatch.setattr(jobs, "account_storage_bytes", lambda: used)
    data = first.get("/api/account/dashboard").json()
    assert data["storage_bytes"] == used
    assert data["storage_target_bytes"] == 1_024_000_000
    assert data["storage_target_remaining_bytes"] == remaining


def test_account_export_contains_saved_records_and_excludes_other_accounts(account_clients):
    first, second, project_id, target_id, _ = account_clients
    compound = {"name": "ethanol", "smiles": "CCO"}
    assert first.post("/api/analysis", json={"compounds": [compound]}).status_code == 200
    job_id = first.post("/api/docking/jobs", json={"compound": compound}).json()["id"]
    with jobs.account_workspace("owner"):
        jobs.save_compounds(project_id, [compound])
        jobs.finish_job(job_id, result={"score": -3.2, "pose_sdf": "saved pose"})
    assert second.post("/api/analysis", json={"compounds": [{"name": "other", "smiles": "CCC"}]}).status_code == 200

    response = first.get("/api/account/export")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    assert response.headers["cache-control"] == "no-store"
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        names = archive.namelist()
        assert json.loads(archive.read(f"projects/{project_id}.json"))["compounds"] == [compound]
        assert json.loads(archive.read(f"custom_targets/{target_id}.json"))["receptor"] == "receptor"
        assert json.loads(archive.read(f"jobs/{job_id}.json"))["result"]["pose_sdf"] == "saved pose"
        comparisons = [name for name in names if name.startswith("comparisons/")]
        assert len(comparisons) == 1
        assert json.loads(archive.read(comparisons[0]))["result"]["results"][0]["name"] == "ethanol"
        assert all(not name.startswith("users/") for name in names)
    with zipfile.ZipFile(io.BytesIO(second.get("/api/account/export").content)) as archive:
        assert f"custom_targets/{target_id}.json" not in archive.namelist()
        assert f"jobs/{job_id}.json" not in archive.namelist()


def test_account_export_uses_snapshot_and_limits_concurrent_exports(account_clients):
    first, _, _, _, _ = account_clients
    with jobs.account_workspace("owner"):
        export = account_export.AccountExport()
        snapshot_path = export.database
        target_id = jobs.create_custom_target("Later", "receptor", "mol2", "ligand", "sdf", "prepared", None)
    assert first.get("/api/account/export").status_code == 409
    with zipfile.ZipFile(io.BytesIO(b"".join(export.stream()))) as archive:
        assert f"custom_targets/{target_id}.json" not in archive.namelist()
    assert not snapshot_path.exists()
    assert first.get("/api/account/export").status_code == 200


def test_account_deletion_protects_active_jobs_dependencies_and_other_accounts(account_clients):
    first, second, _, target_id, tmp_path = account_clients
    with jobs.account_workspace("owner"):
        project_id = jobs.create_project("Target project", target_id)["id"]
        batch_id, job_ids = jobs.create_jobs(project_id, [{"name": "ethanol", "smiles": "CCO"}] * 2)
    root = tmp_path / "account"
    for job_id in job_ids:
        directory = root / "jobs" / job_id
        directory.mkdir(parents=True)
        (directory / "pose.sd").write_text("pose")
    batch = root / "batches" / batch_id
    batch.mkdir(parents=True)
    (batch / "ready").write_text("ready")

    assert second.delete(f"/api/account/projects/{project_id}").status_code == 404
    assert first.delete(f"/api/account/targets/{target_id}").status_code == 409
    assert first.delete(f"/api/account/projects/{project_id}").status_code == 409
    assert first.delete(f"/api/account/docking-jobs/{job_ids[0]}").status_code == 409
    with jobs.account_workspace("owner"):
        jobs.finish_job(job_ids[0], error="failed")
        jobs.finish_job(job_ids[1], result={"score": -1})
    assert first.delete(f"/api/account/docking-jobs/{job_ids[0]}").status_code == 204
    assert not (root / "jobs" / job_ids[0]).exists()
    assert batch.exists()
    assert first.get("/api/account/job-quota").json()["used"] == 2
    assert first.delete(f"/api/account/projects/{project_id}").status_code == 409
    assert first.delete(f"/api/account/docking-jobs/{job_ids[1]}").status_code == 204
    assert not batch.exists()
    assert first.get("/api/account/job-quota").json()["used"] == 2
    assert first.delete(f"/api/account/projects/{project_id}").status_code == 204
    assert first.delete(f"/api/account/targets/{target_id}").status_code == 204
    assert first.delete("/api/account/projects/default").status_code == 409
    assert first.delete("/api/account/project-compounds/default").status_code == 204


def test_account_deletion_of_comparison_is_scoped(account_clients):
    first, second, _, _, _ = account_clients
    response = first.post("/api/analysis", json={"compounds": [{"name": "ethanol", "smiles": "CCO"}]})
    assert response.status_code == 200
    comparison_id = first.get("/api/account/dashboard").json()["comparisons"][0]["id"]
    assert second.delete(f"/api/account/comparisons/{comparison_id}").status_code == 404
    assert first.delete(f"/api/account/comparisons/{comparison_id}").status_code == 204
    assert first.get(f"/api/account/comparisons/{comparison_id}").status_code == 404


def test_account_deletion_reclaims_database_pages(account_clients):
    first, _, _, _, tmp_path = account_clients
    with jobs.account_workspace("owner"):
        target_id = jobs.create_custom_target("Large", "x" * 2_000_000, "mol2", "ligand", "sdf", "prepared", None)
    database = tmp_path / "account" / "jobs.sqlite3"
    before = database.stat().st_size
    assert first.delete(f"/api/account/targets/{target_id}").status_code == 204
    assert database.stat().st_size < before - 1_000_000


def test_account_deletion_rejects_symlinked_job_files(account_clients):
    first, _, _, _, tmp_path = account_clients
    with jobs.account_workspace("owner"):
        job_id = jobs.create_job("ethanol", "CCO")
        jobs.finish_job(job_id, error="failed")
    external = tmp_path / "external"
    external.mkdir()
    (external / "keep").write_text("keep")
    directory = tmp_path / "account" / "jobs"
    directory.mkdir()
    (directory / job_id).symlink_to(external, target_is_directory=True)
    assert first.delete(f"/api/account/docking-jobs/{job_id}").status_code == 500
    assert (external / "keep").read_text() == "keep"
    assert first.get(f"/api/account/docking-jobs/{job_id}").status_code == 200


def test_existing_account_database_is_upgraded_without_losing_usage(monkeypatch, tmp_path):
    root = tmp_path / "account"
    root.mkdir()
    monkeypatch.setenv("MDK_LOCAL_ACCOUNT", "1")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path / "legacy"))
    monkeypatch.setenv("MDK_ACCOUNT_DATA_DIR", str(root))
    with sqlite3.connect(root / "jobs.sqlite3") as db:
        db.execute("""CREATE TABLE jobs (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, smiles TEXT NOT NULL, status TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, result TEXT, error TEXT
        )""")
        db.execute("INSERT INTO jobs (id, name, smiles, status) VALUES (?, ?, ?, ?)",
                   ("a" * 32, "ethanol", "CCO", "failed"))
    with jobs.account_workspace("owner"):
        assert jobs.account_daily_job_quota()["used"] == 1
        assert jobs.delete_account_record("docking-jobs", "a" * 32)
        assert jobs.account_daily_job_quota()["used"] == 1
    with sqlite3.connect(root / "jobs.sqlite3") as db:
        assert db.execute("PRAGMA auto_vacuum").fetchone()[0] == 1


def test_concurrent_accounts_keep_request_workspaces_isolated(account_clients):
    first, second, _, _, _ = account_clients
    barrier = Barrier(2)

    def create_projects(client):
        barrier.wait(timeout=10)
        return {
            client.post("/api/projects", json={"name": "Private project"}).json()["id"]
            for _ in range(5)
        }

    with ThreadPoolExecutor(max_workers=2) as executor:
        first_result = executor.submit(create_projects, first)
        second_result = executor.submit(create_projects, second)
        first_ids = first_result.result()
        second_ids = second_result.result()
    assert first_ids.isdisjoint(second_ids)
    assert first_ids <= {project["id"] for project in first.get("/api/projects").json()}
    assert second_ids.isdisjoint({project["id"] for project in first.get("/api/projects").json()})
    assert second_ids <= {project["id"] for project in second.get("/api/projects").json()}
    assert first_ids.isdisjoint({project["id"] for project in second.get("/api/projects").json()})


def test_account_daily_limit_is_atomic_and_resets_per_utc_day(account_clients):
    first, second, _, _, tmp_path = account_clients
    compound = {"name": "ethanol", "smiles": "CCO"}
    url = "/api/projects/default/docking/jobs"
    response = first.post(url, json={"compounds": [compound] * 99})
    assert response.status_code == 202
    usage = first.get("/api/account/job-quota")
    assert usage.status_code == 200
    assert usage.headers["cache-control"] == "no-store"
    assert set(usage.json()) == {"used", "limit", "resets_at"}
    assert usage.json()["used"] == 99
    assert usage.json()["limit"] == 100
    assert usage.json()["resets_at"].endswith("T00:00:00Z")
    assert second.get("/api/account/job-quota").json()["used"] == 0
    assert first.post(url, json={"compounds": [compound] * 2}).status_code == 429
    assert len(first.get("/api/projects/default/jobs").json()) == 99
    assert first.get("/api/projects/default").json()["compounds"] == [compound] * 99
    assert first.post("/api/docking/jobs", json={"compound": compound}).status_code == 202
    rejected = first.post("/api/docking/jobs", json={"compound": compound})
    assert rejected.status_code == 429
    assert "midnight UTC" in rejected.json()["detail"]
    assert second.post(url, json={"compounds": [compound] * 100}).status_code == 202
    assert second.post("/api/docking/jobs", json={"compound": compound}).status_code == 429
    with sqlite3.connect(tmp_path / "account" / "jobs.sqlite3") as db:
        db.execute("UPDATE job_submissions SET count = count - 1 WHERE day = date('now')")
    assert first.get("/api/account/job-quota").json()["used"] == 99
    assert second.get("/api/account/job-quota").json()["used"] == 100
    assert first.post("/api/docking/jobs", json={"compound": compound}).status_code == 202


def test_concurrent_submissions_cannot_exceed_daily_limit(account_clients):
    _, _, _, _, _ = account_clients
    with jobs.account_workspace("owner"):
        jobs.create_jobs("default", [{"name": "ethanol", "smiles": "CCO"}] * 99)
    barrier = Barrier(2)

    def submit():
        with jobs.account_workspace("owner"):
            barrier.wait(timeout=10)
            try:
                jobs.create_job("ethanol", "CCO")
            except jobs.DailyJobLimitExceeded:
                return "rejected"
            return "accepted"

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: submit(), range(2)))
    assert sorted(results) == ["accepted", "rejected"]
