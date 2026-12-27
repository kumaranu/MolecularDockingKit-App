import io
import json
import os
import shutil
import subprocess
import sys
import time
import types
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from rdkit import Chem
from rdkit.Chem import AllChem

from app import fep, jobs, main, worker


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.delenv("MDK_LOCAL_ACCOUNT", raising=False)
    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(main, "fep_availability", lambda: {"enabled": True})
    return TestClient(main.app)


@pytest.fixture
def structures():
    stream = io.StringIO()
    writer = Chem.SDWriter(stream)
    for name, smiles in (("ligand_a", "CCO"), ("ligand_b", "CCN")):
        molecule = Chem.AddHs(Chem.MolFromSmiles(smiles))
        assert AllChem.EmbedMolecule(molecule, randomSeed=42) == 0
        molecule.SetProp("_Name", name)
        writer.write(molecule)
    writer.flush()
    value = stream.getvalue()
    writer.close()
    return {"name": "Test", "protein": "ATOM      1  N   ALA A   1\nEND\n", "ligands": value}


@pytest.fixture
def fake_fep(monkeypatch):
    module = types.ModuleType("fep_workflows")

    def plan_rbfe(ligands, protein, output, *, repeats):
        transformations = output / "transformations"
        transformations.mkdir(parents=True)
        for name in ("complex.json", "solvent.json"):
            (transformations / name).write_text("{}")
        (output / "ligand_network.graphml").write_text("<graphml/>")
        (output / "fep-workflows.json").write_text(json.dumps({"protocol_repeats": repeats}))
        return output

    def run_leg(transformation, output):
        output.mkdir()
        (output / "result.json").write_text('{"estimate": 1}')
        (output / "fep-workflows.json").write_text("{}")
        return output / "result.json"

    def gather_results(directories, output):
        assert len(directories) == 2
        assert all((directory / "result.json").is_file() for directory in directories)
        output.write_text("ligand_i\tligand_j\tDDG\nA\tB\t1.0\n")
        return output

    module.plan_rbfe = plan_rbfe
    module.run_leg = run_leg
    module.gather_results = gather_results
    monkeypatch.setitem(sys.modules, "fep_workflows", module)


def complete_next_task():
    task = jobs.claim_fep_task()
    assert task is not None
    result = fep.execute(task)
    jobs.finish_fep_task(task["id"], result=result)
    return task


def test_full_fep_lifecycle_and_dependencies(client, structures, fake_fep):
    response = client.post("/api/projects/default/fep/plans", json=structures)
    assert response.status_code == 202
    plan_id = response.json()["id"]
    assert "payload" not in client.get(f"/api/fep/tasks/{plan_id}").json()
    assert client.post(f"/api/fep/plans/{plan_id}/gather").status_code == 409
    complete_next_task()
    plan = client.get(f"/api/fep/tasks/{plan_id}").json()
    assert plan["result"]["transformations"] == ["complex.json", "solvent.json"]
    assert client.get(f"/api/fep/tasks/{plan_id}/artifact/network").text == "<graphml/>"
    assert client.get(f"/api/fep/plans/{plan_id}/transformations/0").status_code == 200
    assert client.get(f"/api/fep/plans/{plan_id}/transformations/2").status_code == 404
    assert client.post(f"/api/fep/plans/{plan_id}/legs", json={"index": 0, "reviewed": False}).status_code == 422
    first = client.post(f"/api/fep/plans/{plan_id}/legs", json={"index": 0, "reviewed": True})
    assert first.status_code == 202
    assert client.post(f"/api/fep/plans/{plan_id}/legs", json={"index": 0, "reviewed": True}).status_code == 409
    assert client.post(f"/api/fep/plans/{plan_id}/gather").status_code == 409
    complete_next_task()
    second = client.post(f"/api/fep/plans/{plan_id}/legs", json={"index": 1, "reviewed": True})
    assert second.status_code == 202
    complete_next_task()
    report = client.post(f"/api/fep/plans/{plan_id}/gather")
    assert report.status_code == 202
    assert client.delete(f"/api/fep/tasks/{first.json()['id']}").status_code == 409
    complete_next_task()
    result = client.get(f"/api/fep/tasks/{report.json()['id']}/artifact/result")
    assert result.status_code == 200
    assert result.text.startswith("ligand_i\tligand_j")
    assert client.delete(f"/api/fep/tasks/{plan_id}").status_code == 409
    for task_id in (report.json()["id"], first.json()["id"], second.json()["id"], plan_id):
        assert client.delete(f"/api/fep/tasks/{task_id}").status_code == 204


def test_failed_leg_can_be_retried_and_plan_inputs_are_validated(client, structures, fake_fep):
    assert client.post("/api/projects/default/fep/plans", json=dict(structures, repeats=1)).status_code == 422
    bad = dict(structures, ligands=structures["ligands"].replace("ligand_a", "../bad"))
    assert client.post("/api/projects/default/fep/plans", json=bad).status_code == 422
    duplicate = dict(structures, ligands=structures["ligands"].replace("ligand_a", "ligand_b"))
    assert client.post("/api/projects/default/fep/plans", json=duplicate).status_code == 422
    plan_id = client.post("/api/projects/default/fep/plans", json=structures).json()["id"]
    complete_next_task()
    task_id = client.post(f"/api/fep/plans/{plan_id}/legs", json={"index": 0, "reviewed": True}).json()["id"]
    task = jobs.claim_fep_task()
    assert task["id"] == task_id
    jobs.finish_fep_task(task_id, error="simulation failed")
    assert client.post(f"/api/fep/plans/{plan_id}/gather").status_code == 409
    assert client.post(f"/api/fep/plans/{plan_id}/legs", json={"index": 0, "reviewed": True}).status_code == 202


def test_two_dimensional_ligand_is_rejected(client, structures):
    molecule = Chem.MolFromSmiles("CCO")
    AllChem.Compute2DCoords(molecule)
    molecule.SetProp("_Name", "flat")
    stream = io.StringIO()
    writer = Chem.SDWriter(stream)
    writer.write(molecule)
    writer.flush()
    invalid = structures["ligands"] + stream.getvalue()
    writer.close()
    response = client.post("/api/projects/default/fep/plans", json=dict(structures, ligands=invalid))
    assert response.status_code == 422
    assert "3D conformer" in response.json()["detail"]


def test_fep_requires_explicit_opt_in_and_timeout(monkeypatch, tmp_path, structures):
    monkeypatch.delenv("MDK_LOCAL_ACCOUNT", raising=False)
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    monkeypatch.delenv("MDK_ENABLE_FEP", raising=False)
    monkeypatch.setattr(main.importlib.util, "find_spec", lambda _: object())
    monkeypatch.setattr(main.shutil, "which", lambda _: "/opt/openfe")
    with TestClient(main.app) as test_client:
        assert not test_client.get("/api/fep").json()["enabled"]
        monkeypatch.setenv("MDK_ENABLE_FEP", "1")
        monkeypatch.delenv("MDK_JOB_TIMEOUT_SECONDS", raising=False)
        assert test_client.post("/api/projects/default/fep/plans", json=structures).status_code == 503
        monkeypatch.setenv("MDK_JOB_TIMEOUT_SECONDS", "3600")
        assert test_client.get("/api/fep").json()["enabled"]


def test_fep_tasks_are_account_isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_LOCAL_ACCOUNT", "1")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path / "legacy"))
    monkeypatch.setenv("MDK_ACCOUNT_DATA_DIR", str(tmp_path / "accounts"))
    with jobs.account_workspace("owner"):
        task_id = jobs.create_fep_task("default", "private", "plan", {"protein": "private"})
    with jobs.account_workspace("a" * 64):
        assert jobs.get_fep_task(task_id) is None
        assert jobs.list_fep_tasks("default") == []


def test_fep_counts_against_account_quota(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_LOCAL_ACCOUNT", "1")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path / "legacy"))
    monkeypatch.setenv("MDK_ACCOUNT_DATA_DIR", str(tmp_path / "accounts"))
    monkeypatch.setattr(jobs, "ACCOUNT_DAILY_JOB_LIMIT", 1)
    with jobs.account_workspace("owner"):
        jobs.create_fep_task("default", "first", "plan", {})
        with pytest.raises(jobs.DailyJobLimitExceeded):
            jobs.create_fep_task("default", "second", "plan", {})
        assert jobs.account_daily_job_quota()["used"] == 1


def test_fep_timeout_terminates_process_group(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("MDK_LOCAL_ACCOUNT", raising=False)
    started = tmp_path / "started"
    marker = tmp_path / "finished"
    original = subprocess.Popen
    script = (
        "import subprocess, sys, time; "
        "subprocess.Popen([sys.executable, '-c', "
        "'import pathlib, sys, time; pathlib.Path(sys.argv[1]).touch(); "
        "time.sleep(2); pathlib.Path(sys.argv[2]).touch()', sys.argv[1], sys.argv[2]]); "
        "time.sleep(10)"
    )

    def spawn(_command, **kwargs):
        return original([sys.executable, "-c", script, str(started), str(marker)], **kwargs)

    monkeypatch.setattr(worker.subprocess, "Popen", spawn)
    with pytest.raises(subprocess.TimeoutExpired):
        worker.execute_fep_with_timeout({"id": "test"}, "owner", 1)
    assert started.exists()
    time.sleep(1.2)
    assert not marker.exists()


def test_worker_claims_enabled_fep_task(monkeypatch, tmp_path):
    monkeypatch.delenv("MDK_LOCAL_ACCOUNT", raising=False)
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("MDK_ENABLE_FEP", "1")
    monkeypatch.setenv("MDK_JOB_TIMEOUT_SECONDS", "60")
    monkeypatch.setattr(sys, "argv", ["worker", "--once"])
    monkeypatch.setattr(worker.shutil, "which", lambda _: "/usr/bin/tool")
    rdock = tmp_path / "rdock" / "data"
    rdock.mkdir(parents=True)
    (rdock / "RbtElements.dat").touch()
    monkeypatch.setenv("RBT_ROOT", str(rdock.parent))
    task_id = jobs.create_fep_task("default", "plan", "plan", {})
    monkeypatch.setattr(worker, "execute_fep_with_timeout", lambda task, workspace, timeout: {
        "transformations": ["complex.json", "solvent.json"],
    })
    worker.main()
    assert jobs.get_fep_task(task_id)["status"] == "completed"


@pytest.mark.skipif(
    not os.environ.get("FEP_INTEGRATION_INPUT_DIR"),
    reason="Set FEP_INTEGRATION_INPUT_DIR to run real OpenFE network planning",
)
def test_real_openfe_planning_through_worker(client):
    inputs = Path(os.environ["FEP_INTEGRATION_INPUT_DIR"])
    response = client.post("/api/projects/default/fep/plans", json={
        "name": "OpenFE tutorial",
        "protein": (inputs / "tyk2_protein.pdb").read_text(),
        "ligands": (inputs / "two_ligands.sdf").read_text(),
        "repeats": 2,
    })
    assert response.status_code == 202
    task = jobs.claim_fep_task()
    result = worker.execute_fep_with_timeout(task, "owner", 600)
    jobs.finish_fep_task(task["id"], result=result)
    assert len(result["transformations"]) == 2
    assert client.get(f"/api/fep/tasks/{task['id']}/artifact/network").status_code == 200


@pytest.mark.skipif(
    not os.environ.get("FEP_INTEGRATION_INPUT_DIR"),
    reason="Set FEP_INTEGRATION_INPUT_DIR to run real OpenFE gathering",
)
def test_real_openfe_gather_through_worker(client):
    inputs = Path(os.environ["FEP_INTEGRATION_INPUT_DIR"]) / "results"
    plan_id = jobs.create_fep_task("default", "tutorial", "plan", {})
    jobs.finish_fep_task(plan_id, result={"transformations": ["complex.json", "solvent.json"]})
    for index, leg in enumerate(("complex", "solvent")):
        task_id = jobs.create_fep_task(
            "default", "tutorial", "leg", {}, plan_id=plan_id, leg_index=index
        )
        directory = fep.task_dir(task_id) / "run"
        directory.mkdir(parents=True)
        name = f"rbfe_lig_ejm_31_{leg}_lig_ejm_42_{leg}.json"
        for repeat in range(3):
            shutil.copyfile(inputs / f"replicate_{repeat}" / name, directory / f"repeat_{repeat}.json")
        jobs.finish_fep_task(task_id, result={"transformation": name})
    response = client.post(f"/api/fep/plans/{plan_id}/gather")
    assert response.status_code == 202
    task = jobs.claim_fep_task()
    assert task["id"] == response.json()["id"]
    result = worker.execute_fep_with_timeout(task, "owner", 120)
    jobs.finish_fep_task(task["id"], result=result)
    table = client.get(f"/api/fep/tasks/{task['id']}/artifact/result")
    assert table.status_code == 200
    assert "lig_ejm_31" in table.text and "lig_ejm_42" in table.text
