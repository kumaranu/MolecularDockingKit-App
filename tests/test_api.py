import json
import math
import os
import sqlite3
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from rdkit import Chem
from rdkit.Chem import AllChem

from app.main import app
from app import admet, jobs

client = TestClient(app)


def test_example_analysis_returns_real_descriptors_and_similarity():
    example = client.get("/api/example").json()
    response = client.post("/api/analysis", json={"compounds": example["compounds"]})
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "completed"
    assert len(result["results"]) == 4
    assert result["results"][0]["similarity_to_first"] == 1
    assert 480 < result["results"][0]["molecular_weight"] < 500
    assert result["results"][0]["structure_svg_base64"]
    assert result["results"][0]["chemdiscovery_descriptors"]["heavy_atoms"] > 0
    assert "admet" not in result
    assert "no docking performed" in result["target"]


def test_admet_availability_limits_and_busy(monkeypatch):
    compound = {"name": "ethanol", "smiles": "CCO"}
    monkeypatch.delenv("MDK_ENABLE_ADMET", raising=False)
    assert client.get("/api/admet").json()["enabled"] is False
    assert client.post("/api/analysis", json={"compounds": [compound], "include_admet": True}).status_code == 503
    assert client.post("/api/analysis", json={"compounds": [compound] * 11, "include_admet": True}).status_code == 422
    monkeypatch.setattr(admet, "availability", lambda: {"enabled": True})
    assert admet._lock.acquire(blocking=False)
    try:
        response = client.post("/api/analysis", json={"compounds": [compound], "include_admet": True})
        assert response.status_code == 429
        assert "busy" in response.json()["detail"].lower()
    finally:
        admet._lock.release()


def test_admet_rejects_bad_model_output(monkeypatch, tmp_path):
    metadata = tmp_path / "resources" / "data"
    metadata.mkdir(parents=True)
    (metadata / "admet.csv").write_text(
        "id,name,category,task_type,units,species,url\nendpoint,Test,Test,regression,unit,human,https://example.org\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(admet, "availability", lambda: {"enabled": True})
    monkeypatch.setattr(admet.resources, "files", lambda _: tmp_path)

    class Model:
        def __init__(self, frame):
            self.frame = frame

        def predict(self, smiles):
            return self.frame

    for frame in [
        pd.DataFrame({"endpoint": [float("nan")]}, index=["CCO"]),
        pd.DataFrame({"endpoint": [1.0]}, index=["CCC"]),
        pd.DataFrame({"unknown": [1.0]}, index=["CCO"]),
    ]:
        monkeypatch.setattr(admet, "_model", Model(frame))
        response = client.post("/api/analysis", json={
            "compounds": [{"name": "ethanol", "smiles": "CCO"}], "include_admet": True,
        })
        assert response.status_code == 503
        assert "failed" in response.json()["detail"].lower()
    assert not admet._lock.locked()


def test_real_admet_predictions_preserve_duplicate_order(monkeypatch):
    pytest.importorskip("admet_ai")
    monkeypatch.setenv("MDK_ENABLE_ADMET", "1")
    compounds = [{"name": name, "smiles": "CCO"} for name in ("first", "second")]
    response = client.post("/api/analysis", json={"compounds": compounds, "include_admet": True})
    assert response.status_code == 200
    result = response.json()
    assert len(result["admet"]["endpoints"]) == 41
    first, second = result["results"]
    assert first["chemdiscovery_descriptors"]["molecular_formula"] == "C2H6O"
    assert first["admet_predictions"] == pytest.approx(second["admet_predictions"], rel=1e-5, abs=1e-7)
    assert set(first["admet_predictions"]) == {item["id"] for item in result["admet"]["endpoints"]}
    assert all(math.isfinite(value) for value in first["admet_predictions"].values())


def test_local_comparison_does_not_create_account_history(monkeypatch, tmp_path):
    monkeypatch.delenv("MDK_LOCAL_ACCOUNT", raising=False)
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    response = client.post("/api/analysis", json={"compounds": [{"name": "ethanol", "smiles": "CCO"}]})
    assert response.status_code == 200
    assert not (tmp_path / "jobs.sqlite3").exists()


def test_optional_similarity_and_invalid_inputs():
    response = client.post(
        "/api/analysis",
        json={"compounds": [{"name": "ethanol", "smiles": "CCO"}], "similarity": False},
    )
    assert response.status_code == 200
    assert "similarity_to_first" not in response.json()["results"][0]
    invalid = client.post("/api/analysis", json={"compounds": [{"name": "bad", "smiles": "invalid"}]})
    assert invalid.status_code == 422
    assert "invalid SMILES" in invalid.json()["detail"]
    assert client.post("/api/analysis", json={"compounds": []}).status_code == 422
    many = [{"name": "ethanol", "smiles": "CCO"}] * 9
    assert client.post("/api/analysis", json={"compounds": many}).status_code == 200


def test_example_page_and_reference_structure_are_served():
    assert client.get("/").status_code == 200
    pdb = client.get("/static/3sxr.pdb")
    assert pdb.status_code == 200
    assert "1N1" in pdb.text


def test_benchmark_catalog_is_public_and_does_not_claim_results(monkeypatch):
    monkeypatch.delenv("MDK_ENABLE_LOCAL_JOBS", raising=False)
    response = client.get("/api/benchmark-cases")
    assert response.status_code == 200
    cases = response.json()
    assert len(cases) == 8
    assert len({case["id"] for case in cases}) == 8
    assert all(case["status"] == "not_tested" for case in cases)
    assert all(case["active_compounds_url"].endswith("/actives_final.ism") for case in cases)
    assert all(case["decoys_url"].endswith("/decoys_final.ism") for case in cases)


def test_docking_status_reports_configured_resource_limits(monkeypatch):
    monkeypatch.setenv("MDK_JOB_TIMEOUT_SECONDS", "1800")
    monkeypatch.setenv("MDK_JOB_CPU_SECONDS", "900")
    monkeypatch.setenv("MDK_JOB_MAX_RSS_MB", "2048")
    monkeypatch.setenv("MDK_JOB_MAX_OUTPUT_MB", "50")
    monkeypatch.setenv("MDK_ACCOUNT_STORAGE_LIMIT_BYTES", "102400")
    data = client.get("/api/docking").json()
    assert data["timeout_seconds"] == "1800"
    assert data["cpu_seconds"] == "900"
    assert data["address_space_mb"] == "2048"
    assert data["output_mb"] == "50"
    assert data["account_storage_limit_bytes"] == "102400"


def test_standalone_md_3d_viewer_contains_all_styles(tmp_path):
    from scripts.verify_md_3d import html_report

    frames = [
        "ethanol\n RDKit          3D\n\n  3  2  0  0  0  0  0  0  0  0999 V2000\n"
        "    0.0000    0.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0\n"
        "    1.2000    0.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0\n"
        "    2.0000    0.5000    0.0000 O   0  0  0  0  0  0  0  0  0  0  0  0\n"
        "  1  2  1  0  0  0\n"
        "  2  3  1  0  0  0\n"
        "M  END\n$$$$\n",
    ]
    report = html_report(frames, "test")
    for style in ("Stick", "Sphere", "Line", "Cross", "Ball and Stick"):
        assert style in report
    assert "const frames =" in report
    assert "frameStyle()" in report
    assert "}, 500);" in report
    assert "Playing" in report


def test_md_app_3d_playback_uses_loaded_frames():
    app_js = (Path(__file__).resolve().parents[1] / "static" / "app.js").read_text(
        encoding="utf-8"
    )
    index_html = (Path(__file__).resolve().parents[1] / "static" / "index.html").read_text(
        encoding="utf-8"
    )
    assert "mdFrameSdfs[frameIndex]" in app_js
    assert "/frame/${frameIndex}/sdf" in app_js
    assert "mdViewer.zoom(2.5)" in app_js
    assert "}, 500);" in app_js
    assert "Playing · frame" in app_js
    assert "ball-stick" in app_js
    assert "Cross" in index_html
    assert "Ball and Stick" in index_html
    assert 'id="md-time-unit"' in index_html
    assert 'id="md-energy-unit"' in index_html
    assert 'id="md-shift-energy"' in index_html
    assert 'id="md-ball-scale"' in index_html
    assert 'id="md-stick-radius"' in index_html
    assert 'id="md-measurement-type"' in index_html
    assert "mdDihedral(" in app_js
    assert "mdDistance(" in app_js
    assert "mdAngle(" in app_js
    assert "await loadMdTrajectory(runId)" in app_js
    assert 'id="md-measurement-chart"' in index_html
    assert "drawMeasurementChart" in app_js
    assert "clearMdMeasurements" in app_js
    assert "mdViewer.addSphere(" in app_js
    assert 'color: "#ffb000"' in app_js
    assert 'id="md-show-atom-labels"' in index_html
    assert 'id="md-add-measurement-series"' in index_html
    assert 'id="md-clear-measurement-series"' in index_html
    assert "mdMeasurementSeries" in app_js
    assert "model.selectedAtoms({}).forEach" in app_js
    assert "mdShowAtomLabels" in app_js
    style_css = (Path(__file__).resolve().parents[1] / "static" / "style.css").read_text(
        encoding="utf-8"
    )
    assert "#md-viewer{position:absolute;inset:0}" in style_css


def test_verify_md_notebook_adds_repository_root_to_path():
    notebook = json.loads(
        (Path(__file__).resolve().parents[1] / "notebooks" / "verify_md_3d.ipynb").read_text(
            encoding="utf-8"
        )
    )
    source = "\n".join(
        "".join(cell["source"])
        for cell in notebook["cells"]
        if cell["cell_type"] == "code"
    )
    assert "repo_root" in source
    assert "sys.path" in source
    assert "from scripts.verify_md_3d import" in source
    assert "ThreadingHTTPServer" in source
    assert "IFrame(viewer_url" in source


def test_md_frame_svg_endpoint_renders(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    project = jobs.create_project("MD SVG", "3sxr")["id"]
    run_id = jobs.create_md_run(
        project,
        "ethanol",
        "CCO",
        {
            "steps": 2,
            "timestep_fs": 0.5,
            "temperature_k": 300,
            "friction_per_fs": 0.01,
            "sample_interval": 1,
            "seed": 42,
        },
    )
    trajectory_sdf = (
        "ethanol\n"
        " RDKit          3D\n\n"
        "  3  2  0  0  0  0  0  0  0  0999 V2000\n"
        "    0.0000    0.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0\n"
        "    1.2000    0.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0\n"
        "    2.0000    0.5000    0.0000 O   0  0  0  0  0  0  0  0  0  0  0  0\n"
        "  1  2  1  0  0  0\n"
        "  2  3  1  0  0  0\n"
        "M  END\n"
        ">  <FRAME>\n0\n\n"
        "M  END\n"
    )
    jobs.finish_md_run(
        run_id,
        result={
            "trajectory_frames": 1,
            "trajectory_sdf": trajectory_sdf,
            "final_sdf": trajectory_sdf,
            "energies_csv": "step,time_fs,potential_energy_ev\n",
            "limitations": [],
        },
    )
    response = client.get(f"/api/md/runs/{run_id}/frame/0/svg")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/svg+xml")
    assert "<svg" in response.text
    assert "bounds" in response.text.lower() or len(response.text) > 100
    sdf_response = client.get(f"/api/md/runs/{run_id}/frame/0/sdf")
    assert sdf_response.status_code == 200
    assert sdf_response.headers["content-type"].startswith("chemical/x-mdl-sdfile")
    assert "V2000" in sdf_response.text
    assert "$$$$" in sdf_response.text


def test_execute_mep_worker_with_emt(monkeypatch, tmp_path):
    from app import worker

    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    run = {
        "id": "n" * 32,
        "name": "hydrogen path",
        "reactant_xyz": "1\nReactant\nH -1.0 0.0 0.0\n",
        "product_xyz": "1\nProduct\nH 1.0 0.0 0.0\n",
        "config": json.dumps({
            "images": 5,
            "fmax": 0.02,
            "steps": 500,
            "spring": 0.1,
            "interpolation": "linear",
            "climb": True,
            "calculator": "emt",
            "model_b64": None,
        }),
    }
    result = worker.execute_mep(run)
    assert result["workflow"] == "ASE NEB/CI-NEB minimum-energy path"
    assert result["path_frames"] == 5
    assert "relative_to_reactant_eV" in result["energies_csv"]
    assert result["highest_image"] >= 0
    assert set(result["analysis"]) == {
        "reactant_relative_ev",
        "product_relative_ev",
        "highest_image_relative_ev",
        "forward_barrier_ev",
        "reverse_barrier_ev",
        "barrier_asymmetry_ev",
        "energy_range_ev",
        "highest_stage_residual_ev_per_a",
        "image_count",
    }
    assert "forward_barrier_ev" in result["analysis_csv"]
    assert set(result["output_sha256"]) == {"path_xyz", "energies_csv", "metadata"}


def test_mace_model_default_and_upload_selection(monkeypatch, tmp_path):
    from app import jobs, worker

    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    default_model = jobs.ROOT / "models" / "MACE_model_cpu_double.model"
    assert default_model.is_file()

    mace_calculators = pytest.importorskip("mace.calculators")
    if not hasattr(mace_calculators, "MACECalculator"):
        pytest.skip("MACE calculator is unavailable")

    run_default = {
        "id": "m" * 32,
        "name": "MACE selection",
        "reactant_xyz": "1\nReactant\nH -1.0 0.0 0.0\n",
        "product_xyz": "1\nProduct\nH 1.0 0.0 0.0\n",
        "config": json.dumps({
            "images": 3,
            "fmax": 0.05,
            "steps": 0,
            "spring": 0.1,
            "interpolation": "linear",
            "climb": False,
            "calculator": "mace",
            "model_b64": None,
        }),
    }
    result = worker.execute_mep(run_default)
    assert result["path_frames"] == 3
    assert result["calculator"]["details"]["calculator"] == "mace"

    override_bytes = b"trusted override model"
    run_override = dict(run_default)
    run_override["id"] = "u" * 32
    config = json.loads(run_override["config"])
    config["model_b64"] = override_bytes.decode("latin1")
    run_override["config"] = json.dumps(config)
    try:
        worker.execute_mep(run_override)
    except Exception as exc:
        message = str(exc).lower()
        assert any(token in message for token in ("mace", "model", "mark", "pickle", "unpickl"))


@pytest.mark.skipif(
    not os.environ.get("MDK_TEST_MACE_MODEL"),
    reason="set MDK_TEST_MACE_MODEL to a trusted local MACE model for the real-model smoke test",
)
def test_mace_neb_real_model_smoke(monkeypatch, tmp_path):
    from app import worker

    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    model_path = Path(os.environ["MDK_TEST_MACE_MODEL"]).resolve(strict=True)
    run = {
        "id": "r" * 32,
        "name": "MACE real model smoke",
        "reactant_xyz": "1\nReactant\nH -1.0 0.0 0.0\n",
        "product_xyz": "1\nProduct\nH 1.0 0.0 0.0\n",
        "config": json.dumps({
            "images": 3,
            "fmax": 0.05,
            "steps": 1,
            "spring": 0.1,
            "interpolation": "linear",
            "climb": False,
            "calculator": "mace",
            "model_b64": model_path.read_bytes().decode("latin1"),
        }),
    }
    result = worker.execute_mep(run)
    assert result["workflow"] == "ASE NEB/CI-NEB minimum-energy path"
    assert result["path_frames"] == 3
    assert "energies_csv" in result


    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    availability = client.get("/api/mep")
    assert availability.status_code == 200
    assert set(availability.json()) >= {"enabled", "available", "mace_available", "limitations"}
    assert "default_mace_model_available" in availability.json()

    project = client.get("/api/projects").json()[0]
    submitted = client.post(
        f"/api/projects/{project['id']}/mep/runs",
        json={
            "name": "hydrogen transfer",
            "reactant_xyz": "1\nReactant\nH -1.0 0.0 0.0\n",
            "product_xyz": "1\nProduct\nH 1.0 0.0 0.0\n",
            "images": 5,
            "fmax": 0.05,
            "steps": 50,
            "spring": 0.1,
            "interpolation": "linear",
            "climb": True,
            "calculator": "emt",
            "model_b64": None,
        },
    )
    assert submitted.status_code == 202
    run_id = submitted.json()["id"]
    runs = client.get(f"/api/projects/{project['id']}/mep/runs").json()
    assert len(runs) == 1
    assert runs[0]["id"] == run_id
    assert runs[0]["config"]["images"] == 5

    mace_submitted = client.post(
        f"/api/projects/{project['id']}/mep/runs",
        json={
            "name": "mace default model",
            "reactant_xyz": "1\nReactant\nH -1.0 0.0 0.0\n",
            "product_xyz": "1\nProduct\nH 1.0 0.0 0.0\n",
            "images": 5,
            "fmax": 0.05,
            "steps": 50,
            "spring": 0.1,
            "interpolation": "linear",
            "climb": True,
            "calculator": "mace",
            "model_b64": None,
        },
    )
    assert mace_submitted.status_code == 202

    jobs.finish_mep_run(
        run_id,
        result={
            "path_frames": 5,
            "highest_image": 2,
            "path_xyz": (
                "1\nFrame 0\nH -1.0 0.0 0.0\n"
                "1\nFrame 1\nH -0.5 0.0 0.0\n"
                "1\nFrame 2\nH 0.0 0.0 0.0\n"
                "1\nFrame 3\nH 0.5 0.0 0.0\n"
                "1\nFrame 4\nH 1.0 0.0 0.0\n"
            ),
            "energies_csv": "image,energy_eV,relative_to_reactant_eV\n0,0,0\n1,1,1\n",
            "analysis_csv": "metric,value,unit\nforward_barrier_ev,1.0,eV\n",
            "metadata": {"stages": [], "converged": True},
            "stages": [],
            "limitations": [],
        },
    )
    frame = client.get(f"/api/mep/runs/{run_id}/frame/2/xyz")
    assert frame.status_code == 200
    assert "H" in frame.text
    energy = client.get(f"/api/mep/runs/{run_id}/energies")
    assert energy.status_code == 200
    assert "relative_to_reactant_eV" in energy.text
    analysis = client.get(f"/api/mep/runs/{run_id}/analysis")
    assert analysis.status_code == 200
    assert "forward_barrier_ev" in analysis.text


def test_completed_mep_run_does_not_use_failed_ui(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    project = jobs.create_project("completed MEP", "3sxr")["id"]
    run_id = jobs.create_mep_run(
        project,
        "completed run",
        "1\nReactant\nH -1 0 0\n",
        "1\nProduct\nH 1 0 0\n",
        {
            "images": 3,
            "fmax": 0.05,
            "steps": 50,
            "spring": 0.1,
            "interpolation": "linear",
            "climb": True,
            "calculator": "emt",
            "model_b64": None,
        },
    )
    jobs.finish_mep_run(run_id, result={"converged": True, "path_frames": 3, "highest_image": 1})
    run = client.get(f"/api/mep/runs/{run_id}").json()
    assert run["status"] == "completed"
    assert run["error"] is None
    assert run["result"]["converged"] is True


def test_failed_mep_error_log_is_downloadable(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    project = jobs.create_project("MEP errors", "3sxr")["id"]
    run_id = jobs.create_mep_run(
        project,
        "failed mace run",
        "1\nReactant\nH -1 0 0\n",
        "1\nProduct\nH 1 0 0\n",
        {
            "images": 5,
            "fmax": 0.05,
            "steps": 50,
            "spring": 0.1,
            "interpolation": "linear",
            "climb": True,
            "calculator": "mace",
            "model_b64": None,
        },
    )
    jobs.finish_mep_run(
        run_id,
        error="MACE model initialization failed",
        result={"error_log": "RuntimeError: MACE model initialization failed\n\nTraceback:\nMACE test traceback\n"},
    )
    workdir = tmp_path / "mep-runs" / run_id / "neb-output"
    workdir.mkdir(parents=True)
    (workdir / "neb.log").write_text("partial NEB diagnostic\n", encoding="utf-8")
    response = client.get(f"/api/mep/runs/{run_id}/error-log")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert "MACE model initialization failed" in response.text
    assert "MACE test traceback" in response.text
    assert "partial NEB diagnostic" in response.text


def test_md_availability_and_run_history(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    availability = client.get("/api/md")
    assert availability.status_code == 200
    assert set(availability.json()) >= {"enabled", "available", "limitations"}

    project = client.get("/api/projects").json()[0]
    submitted = client.post(
        f"/api/projects/{project['id']}/md/runs",
        json={
            "compound": {"name": "ethanol", "smiles": "CCO"},
            "steps": 10,
            "timestep_fs": 0.5,
            "temperature_k": 300,
            "friction_per_fs": 0.01,
            "sample_interval": 5,
            "seed": 42,
        },
    )
    assert submitted.status_code == 202
    run_id = submitted.json()["id"]
    runs = client.get(f"/api/projects/{project['id']}/md/runs").json()
    assert len(runs) == 1
    assert runs[0]["id"] == run_id
    assert runs[0]["config"]["steps"] == 10
    assert client.get(f"/api/md/runs/{run_id}").json()["status"] == "queued"

    run = jobs.get_md_run(run_id)
    assert run is not None
    assert "trajectory_sdf" not in (run["result"] or {})


def test_local_docking_requires_opt_in_and_tracks_job(monkeypatch, tmp_path):
    monkeypatch.delenv("MDK_ENABLE_LOCAL_JOBS", raising=False)
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    payload = {"compound": {"name": "Ethanol", "smiles": "CCO"}}
    assert client.post("/api/docking/jobs", json=payload).status_code == 503

    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    response = client.post("/api/docking/jobs", json=payload)
    assert response.status_code == 202
    job_id = response.json()["id"]
    assert client.get(f"/api/docking/jobs/{job_id}").json()["status"] == "queued"
    assert jobs.claim_job()["id"] == job_id
    assert client.get(f"/api/docking/jobs/{job_id}").json()["status"] == "running"
    jobs.finish_job(job_id, error="Docking failed")
    job = client.get(f"/api/docking/jobs/{job_id}").json()
    assert job["status"] == "failed"
    assert job["error"] == "Docking failed"
    assert client.get("/api/docking/jobs/not-a-job").status_code == 404


def test_local_docking_accepts_larger_batches_and_disconnected_compounds(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    payload = {"compound": {"name": "Salt", "smiles": "[Na+].[Cl-]"}}
    assert client.post("/api/docking/jobs", json=payload).status_code == 202
    payload = {"compound": {"name": "Ethanol", "smiles": "CCO"}}
    for _ in range(8):
        assert client.post("/api/docking/jobs", json=payload).status_code == 202
    assert client.post("/api/docking/jobs", json=payload).status_code == 202
    large = {"compound": {"name": "Long chain", "smiles": "C" * 101}}
    assert client.post("/api/docking/jobs", json=large).status_code == 202


def test_interrupted_jobs_fail_without_affecting_queued_jobs(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    running = jobs.create_job("first", "CCO")
    queued = jobs.create_job("second", "CCC")
    assert jobs.claim_job()["id"] == running
    jobs.fail_interrupted_jobs()
    assert jobs.get_job(running)["status"] == "failed"
    assert jobs.get_job(queued)["status"] == "queued"


def test_projects_save_compounds_and_isolate_batch_history(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    project = client.post("/api/projects", json={"name": "Kinase investigation"}).json()
    project_id = project["id"]
    compounds = [
        {"name": "ethanol", "smiles": "CCO"},
        {"name": "propane", "smiles": "CCC"},
    ]
    assert client.put(f"/api/projects/{project_id}/compounds", json={"compounds": compounds}).status_code == 200
    response = client.post(f"/api/projects/{project_id}/docking/jobs", json={"compounds": compounds})
    assert response.status_code == 202
    assert len(response.json()["job_ids"]) == 2
    assert client.get(f"/api/projects/{project_id}").json()["compounds"] == compounds
    history = client.get(f"/api/projects/{project_id}/jobs").json()
    assert {job["name"] for job in history} == {"ethanol", "propane"}
    assert all(job["batch_id"] == response.json()["batch_id"] for job in history)
    assert all(job["smiles"] in {"CCO", "CCC"} for job in history)
    assert all(job["target_id"] == "3sxr" for job in history)
    assert all("has_pose" in job for job in history)
    assert client.get("/api/projects/default/jobs").json() == []
    job_id = response.json()["job_ids"][0]
    jobs.finish_job(job_id, result={"score": -12.3})
    assert next(item for item in client.get(f"/api/projects/{project_id}/jobs").json() if item["id"] == job_id)["score"] == -12.3


def test_batch_validation_is_atomic(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    good = {"name": "ethanol", "smiles": "CCO"}
    bad = {"name": "invalid", "smiles": "not-smiles"}
    url = "/api/projects/default/docking/jobs"
    assert client.post(url, json={"compounds": [good, bad]}).status_code == 422
    assert client.get("/api/projects/default/jobs").json() == []
    assert client.post(url, json={"compounds": [good] * 7}).status_code == 202
    assert client.post(url, json={"compounds": [good] * 2}).status_code == 202
    assert len(client.get("/api/projects/default/jobs").json()) == 9
    assert client.post("/api/projects/missing/docking/jobs", json={"compounds": [good]}).status_code == 404


def test_filesystem_artifact_store(monkeypatch, tmp_path):
    from app.adapters.filesystem_artifact_store import FilesystemArtifactStore

    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    store = FilesystemArtifactStore()
    path = store.write_text("mep", "artifact-test", "neb-output/path.xyz", "2\nH\nH 0 0 0\n")
    assert path.is_file()
    assert store.read_text("mep", "artifact-test", "neb-output/path.xyz").startswith("2\n")
    store.write_bytes("md", "artifact-test", "trajectory.sdf", b"")
    assert store.read_bytes("md", "artifact-test", "trajectory.sdf") == b""


def test_core_run_domain_types():
    from app.domain import RunOutcome, RunStatus, validate_run_outcome

    assert RunStatus.COMPLETED.value == "completed"
    completed = validate_run_outcome(RunOutcome.completed({"score": -10.0}))
    assert completed.status == RunStatus.COMPLETED
    assert completed.error is None
    failed = validate_run_outcome(RunOutcome.failed("worker failed"))
    assert failed.status == RunStatus.FAILED
    assert failed.result is None


def test_api_integration_helpers():
    from app.presentation.api import api_status, conflict, not_found, unavailable, validation_error

    status = api_status(True, True, ["test limitation"])
    assert status["enabled"] is True
    assert status["available"] is True
    assert status["limitations"] == ["test limitation"]
    assert not_found("missing").status_code == 404
    assert conflict("busy").status_code == 409
    assert unavailable("disabled").status_code == 503
    assert validation_error("invalid").status_code == 422


def test_layout_prototype_assets_are_available():
    html = (Path(__file__).resolve().parents[1] / "static" / "index.html").read_text()
    css = (Path(__file__).resolve().parents[1] / "static" / "style.css").read_text()
    javascript = (Path(__file__).resolve().parents[1] / "static" / "app.js").read_text()
    account_html = (
        Path(__file__).resolve().parents[1] / "static" / "account.html"
    ).read_text()
    for theme in (
        "scientific", "arctic", "midnight", "graphite", "evergreen", "warm",
        "cobalt", "aurora", "spectral", "terminal", "bauhaus", "ink", "studio",
    ):
        assert f'value="{theme}"' in account_html
    assert "Workflow sidebar" not in html
    assert "Pipeline" not in html
    assert "Task cards" not in html
    assert "Wizard" not in html
    assert "mdk-layout-prototype" in javascript
    assert 'body[data-layout-prototype="left-tabs"]' in css
    assert 'body[data-theme="midnight"]' in css
    assert 'body[data-theme="terminal"]' in css
    assert 'body[data-theme="spectral"]' in css
    assert 'body[data-theme="studio"]' in css
    assert 'class="layout-prototype-bar"' not in html
    assert 'id="appearance-layout"' in account_html
    assert 'id="appearance-theme"' in account_html
    for layout in ("tabs", "left-tabs", "single"):
        assert f'value="{layout}"' in account_html
    assert '"Choose a target"' in javascript
    assert '"Docking jobs"' in javascript
    assert 'id="calculator-experimental"' in html
    assert "Special experimental calculator area" in html


def test_calculator_catalog_separates_available_and_experimental_engines(monkeypatch):
    monkeypatch.setenv("MDK_ALLOW_EXPERIMENTAL_CALCULATORS", "1")
    response = client.get("/api/calculators")
    assert response.status_code == 200
    data = response.json()
    assert data["experimental_enabled"] is True
    assert isinstance(data["engines"], list)
    assert isinstance(data["experimental_engines"], list)
    available_ids = {item["id"] for item in data["engines"]}
    experimental_ids = {item["id"] for item in data["experimental_engines"]}
    assert available_ids.isdisjoint(experimental_ids)


def test_hosted_calculators_reject_unapproved_executables_and_models(monkeypatch, tmp_path):
    from app import calculator_catalog

    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    monkeypatch.setenv("MDK_HOSTED_CALCULATORS", "1")
    monkeypatch.setenv("MDK_ALLOW_EXPERIMENTAL_CALCULATORS", "1")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(calculator_catalog, "available_engine_ids", lambda: ("pyscf",))
    project = client.get("/api/projects").json()[0]
    url = f"/api/projects/{project['id']}/calculator/runs"
    payload = {
        "name": "water",
        "geometry_xyz": "2\nH2\nH 0 0 0\nH 0 0 0.74\n",
        "engine": "pyscf",
        "executable": "server-managed",
        "method": "HF",
        "basis": "STO-3G",
    }
    assert client.post(url, json={**payload, "executable": "/bin/true"}).status_code == 422
    assert client.post(url, json={**payload, "model_b64": "bW9kZWw="}).status_code == 422
    assert client.post(url, json={**payload, "nprocs": 2}).status_code == 422
    assert client.post(url, json={**payload, "engine": "xtb", "method": "GFN2-xTB", "basis": "none"}).status_code == 422
    assert client.post(url, json=payload).status_code == 202
    catalog = client.get("/api/calculators").json()
    assert catalog["hosted_calculators"] is True
    assert catalog["experimental_enabled"] is False


def test_hosted_catalog_only_lists_installed_approved_engines(monkeypatch):
    from app import calculator_catalog

    monkeypatch.setenv("MDK_HOSTED_CALCULATORS", "1")
    monkeypatch.setattr(calculator_catalog, "_hosted_worker_available", lambda engine: engine == "xtb")
    assert calculator_catalog.available_engine_ids() == ("xtb",)


def test_hosted_mep_rejects_custom_calculators_and_models(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    monkeypatch.setenv("MDK_HOSTED_CALCULATORS", "1")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    project = client.get("/api/projects").json()[0]
    url = f"/api/projects/{project['id']}/mep/runs"
    payload = {
        "name": "H2",
        "reactant_xyz": "2\nH2\nH 0 0 0\nH 0 0 0.74\n",
        "product_xyz": "2\nH2\nH 0 0 0\nH 0 0 1.2\n",
        "calculator": "emt",
    }
    assert client.post(url, json={**payload, "calculator": "pyscf"}).status_code == 422
    assert client.post(url, json={**payload, "calculator_executable": "/bin/true"}).status_code == 422
    assert client.post(url, json={**payload, "model_b64": "bW9kZWw="}).status_code == 422
    assert client.post(url, json=payload).status_code == 202


def test_hosted_worker_runs_server_managed_pyscf(monkeypatch, tmp_path):
    pytest.importorskip("pyscf")
    from app.executors.calculator import _execute_calculator

    monkeypatch.setenv("MDK_HOSTED_CALCULATORS", "1")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("OMP_NUM_THREADS", "1")
    run = {
        "id": "pyscf-smoke",
        "name": "H2",
        "geometry_xyz": "2\nH2\nH 0 0 0\nH 0 0 0.74\n",
        "config": json.dumps({
            "engine": "pyscf",
            "executable": "server-managed",
            "method": "HF",
            "basis": "STO-3G",
            "charge": 0,
            "multiplicity": 1,
            "nprocs": 1,
            "options": {},
        }),
    }
    result = _execute_calculator(run)
    assert result["energy_ev"] == pytest.approx(-30.3885686, abs=1e-4)


def test_hosted_worker_rejects_previously_queued_custom_executable(monkeypatch, tmp_path):
    from app.executors.calculator import _execute_calculator

    monkeypatch.setenv("MDK_HOSTED_CALCULATORS", "1")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    run = {
        "id": "legacy",
        "name": "H2",
        "geometry_xyz": "2\nH2\nH 0 0 0\nH 0 0 0.74\n",
        "config": json.dumps({"engine": "pyscf", "executable": "/bin/true", "nprocs": 1}),
    }
    with pytest.raises(RuntimeError, match="not allowed in hosted mode"):
        _execute_calculator(run)


def test_model_calculator_requires_uploaded_model(monkeypatch):
    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    monkeypatch.setenv("MDK_DATA_DIR", "/tmp")
    project = client.get("/api/projects").json()[0]
    response = client.post(
        f"/api/projects/{project['id']}/calculator/runs",
        json={
            "name": "missing model",
            "geometry_xyz": "1\nH\nH 0 0 0\n",
            "engine": "mace_mp",
            "executable": "python",
            "method": "MACE-MP",
            "basis": "none",
            "charge": 0,
            "multiplicity": 1,
            "nprocs": 1,
            "options": {},
        },
    )
    assert response.status_code == 422
    assert "requires an uploaded trusted model" in response.json()["detail"]


def test_catalog_router_preserves_api_paths(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.presentation.catalog_routes import catalog_router

    application = FastAPI()
    application.include_router(catalog_router(Path("/tmp"), [{"name": "ethanol", "smiles": "CCO"}]))
    with TestClient(application) as catalog_client:
        assert catalog_client.get("/api/example").json()["compounds"][0]["name"] == "ethanol"
        assert catalog_client.get("/api/benchmark-cases").status_code == 200
        assert catalog_client.get("/api/admet").status_code == 200


def test_workflow_router_composition():
    from app.presentation.router_composition import workflow_routers

    routers = workflow_routers()
    assert set(routers) == {
        "docking", "mep", "md", "calculator", "fep", "projects", "targets", "analysis"
    }


def test_application_composition_root():
    from app.composition import create_application_composition
    from app.domain import RunStatus

    composition = create_application_composition()
    assert composition.mep_repository is not None
    assert composition.calculator_repository is not None
    assert composition.md_repository is not None
    assert composition.docking_repository is not None
    assert composition.fep_repository is not None
    assert composition.project_repository is not None
    assert composition.target_repository is not None
    assert composition.molecular_analysis is not None
    assert composition.subprocess_executor is not None
    assert composition.run_coordinator is not None
    assert composition.run_coordinator.normalize_status({"status": "running"}) == RunStatus.RUNNING


def test_application_architecture_routes_are_registered():
    from app.main import app

    paths = set(app.openapi()["paths"])
    assert "/api/example" in paths
    assert "/api/targets" in paths
    assert "/api/projects" in paths
    assert "/api/analysis" in paths
    assert "/api/docking" in paths
    assert "/api/docking/jobs/{job_id}" in paths


def test_subprocess_execution_adapter(monkeypatch, tmp_path):
    from app.adapters.subprocess_execution import SubprocessExecutionAdapter

    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    adapter = SubprocessExecutionAdapter()
    assert hasattr(adapter, "execute")
    assert callable(adapter.execute)


def test_runtime_and_deployment_settings(monkeypatch, tmp_path):
    from app.config import RuntimeSettings
    from app.deployment import DeploymentSettings

    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    monkeypatch.setenv("MDK_ENABLE_FEP", "1")
    monkeypatch.setenv("MDK_JOB_TIMEOUT_SECONDS", "1800")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path / "var"))
    monkeypatch.setenv("MDK_ACCOUNT_DATA_DIR", str(tmp_path / "var-account"))
    settings = RuntimeSettings.from_environment(tmp_path)
    assert settings.enable_local_jobs is True
    assert settings.enable_fep is True
    assert settings.job_timeout_seconds == 1800
    assert settings.data_dir == (tmp_path / "var").resolve()

    deployment = DeploymentSettings.from_environment()
    assert deployment.web_service == "mdk-web.service"
    assert deployment.worker_service == "mdk-worker.service"
    assert deployment.public_url


def test_deployment_adapter_forwards_settings(monkeypatch, tmp_path):
    from app.adapters.local_deployment import LocalDeploymentAdapter
    from app.deployment import DeploymentSettings
    from app.use_cases.deployment import deploy

    captured = {}

    def fake_run(command, *, cwd, env, check):
        captured.update(command=command, cwd=cwd, env=env, check=check)

    monkeypatch.setattr("app.adapters.local_deployment.subprocess.run", fake_run)
    settings = DeploymentSettings(
        host="example.com",
        user="deploy",
        ssh_key="/tmp/key",
        app_dir="/srv/app",
        public_url="https://example.com",
        web_service="mdk-web.service",
        worker_service="mdk-worker.service",
    )
    deploy(LocalDeploymentAdapter(tmp_path), settings)
    assert captured["command"] == ["bash", str(tmp_path / "scripts" / "deploy_to_oracle.sh")]
    assert captured["cwd"] == tmp_path
    assert captured["env"]["ORACLE_HOST"] == "example.com"
    assert captured["env"]["ORACLE_APP_DIR"] == "/srv/app"
    assert captured["check"] is True


def test_presentation_schema_module(monkeypatch):
    from app.presentation.schemas import (
        Compound,
        FEPPlanRequest,
        MEPRunRequest,
        ProjectRequest,
    )

    assert Compound(name="ethanol", smiles="CCO").name == "ethanol"
    assert ProjectRequest(name="test", target_id="3sxr").target_id == "3sxr"
    assert MEPRunRequest(
        name="H2",
        reactant_xyz="2\nH\nH 0 0 0\n",
        product_xyz="2\nH\nH 1 0 0\n",
    ).calculator == "emt"
    assert FEPPlanRequest(
        name="FEP",
        protein="ATOM",
        ligands="SDF",
        repeats=3,
    ).repeats == 3


def test_molecular_analysis_adapter_and_use_case():
    from app.adapters.molecular_analysis import RDKitMolecularAnalysisService
    from app.use_cases.analysis import analyze_compounds

    result = analyze_compounds(
        RDKitMolecularAnalysisService(),
        [{"name": "ethanol", "smiles": "CCO"}],
        {"id": "3sxr", "name": "BMX kinase", "pdb": "3SXR"},
        include_admet=False,
        similarity=True,
        app_version="test",
    )
    assert result["status"] == "completed"
    assert result["results"][0]["canonical_smiles"] == "CCO"
    assert result["results"][0]["similarity_to_first"] == 1


def test_optional_package_version_is_reported_when_metadata_is_missing(monkeypatch):
    from importlib.metadata import PackageNotFoundError
    from app.adapters import molecular_analysis

    def missing(name):
        raise PackageNotFoundError(name)

    monkeypatch.setattr(molecular_analysis, "version", missing)
    assert molecular_analysis.package_version("admet-ai") == "not-installed"


def test_route_package_version_is_reported_when_metadata_is_missing(monkeypatch):
    from importlib.metadata import PackageNotFoundError
    from app.presentation import analysis_routes

    def missing(name):
        raise PackageNotFoundError(name)

    monkeypatch.setattr(analysis_routes, "version", missing)
    assert analysis_routes.package_version("admet-ai") == "not-installed"


def test_target_repository_and_use_cases(monkeypatch, tmp_path):
    from app.adapters.sqlite_target_repository import SQLiteTargetRepository
    from app.use_cases.targets import create_target, get_target, list_targets

    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    repository = SQLiteTargetRepository()
    target_id = create_target(
        repository,
        "Repository target",
        "@<TRIPOS>MOLECULE\nprepared\n@<TRIPOS>ATOM\n",
        "mol2",
        "ligand",
        "sdf",
        "prepared",
        None,
    )
    assert get_target(repository, target_id)["name"] == "Repository target"
    assert target_id in {target["id"] for target in list_targets(repository)}


def test_project_repository_and_identity_adapter(monkeypatch, tmp_path):
    from app.adapters.sqlite_project_repository import SQLiteProjectRepository
    from app.use_cases.projects import list_projects, create_project, get_project, save_project_compounds

    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    repository = SQLiteProjectRepository()
    project = create_project(repository, "Architecture test", "3sxr")
    assert get_project(repository, project["id"])["name"] == "Architecture test"
    assert save_project_compounds(repository, project["id"], [{"name": "ethanol", "smiles": "CCO"}])
    assert project["id"] in {item["id"] for item in list_projects(repository)}


def test_sqlite_mep_repository_and_use_cases(monkeypatch, tmp_path):
    from app.adapters.sqlite_mep_repository import SQLiteMEPRepository
    from app.use_cases.mep import submit_mep, list_mep_runs, get_mep_run

    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    repository = SQLiteMEPRepository()
    run_id = submit_mep(
        repository,
        "default",
        "repository MEP",
        "2\nReactant\nH -0.375 0 0\nH 0.375 0 0\n",
        "2\nProduct\nH -0.75 0 0\nH 0.75 0 0\n",
        {"calculator": "emt", "images": 5},
    )
    assert get_mep_run(repository, run_id)["status"] == "queued"
    assert list_mep_runs(repository, "default")[0]["id"] == run_id
    claimed = repository.claim()
    assert claimed["id"] == run_id
    repository.finish(run_id, result={"path_frames": 5, "converged": True})
    assert get_mep_run(repository, run_id)["status"] == "completed"


def test_workflow_executor_adapters(monkeypatch):
    from app import worker
    from app.adapters.mep_executor import ASEMEPExecutor
    from app.adapters.calculator_executor import ASECalculatorExecutor

    monkeypatch.setattr(worker, "_execute_mep", lambda run: {"workflow": "mep", "run": run["id"]})
    monkeypatch.setattr(worker, "_execute_calculator", lambda run: {"workflow": "calculator", "run": run["id"]})
    assert ASEMEPExecutor().execute({"id": "mep-1"})["workflow"] == "mep"
    assert ASECalculatorExecutor().execute({"id": "calc-1"})["workflow"] == "calculator"


def test_fep_repository_and_executor_adapters(monkeypatch, tmp_path):
    from app import fep
    from app.adapters.sqlite_fep_repository import SQLiteFEPRepository
    from app.adapters.fep_executor import OpenFEFEPExecutor
    from app.use_cases.fep import submit_fep, list_fep_tasks, get_fep_task

    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    monkeypatch.setenv("MDK_ENABLE_FEP", "1")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    repository = SQLiteFEPRepository()
    task_id = submit_fep(
        repository,
        "default",
        "FEP plan",
        "plan",
        {"protein": "prepared", "ligands": "ligands", "repeats": 3},
    )
    assert get_fep_task(repository, task_id)["status"] == "queued"
    assert list_fep_tasks(repository, "default")[0]["id"] == task_id
    claimed = repository.claim()
    assert claimed["id"] == task_id
    repository.finish(task_id, result={"transformations": ["a.json"]})
    assert get_fep_task(repository, task_id)["status"] == "completed"

    monkeypatch.setattr(fep, "execute", lambda task: {"workflow": "fep", "task": task["id"]})
    assert OpenFEFEPExecutor().execute({"id": "fep-1"})["workflow"] == "fep"


def test_docking_repository_and_executor_adapters(monkeypatch, tmp_path):
    from app import worker
    from app.adapters.sqlite_docking_repository import SQLiteDockingRepository
    from app.adapters.docking_executor import RDockDockingExecutor
    from app.use_cases.docking import submit_docking, submit_docking_batch, list_docking_jobs, get_docking_job

    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    repository = SQLiteDockingRepository()
    job_id = submit_docking(repository, "ethanol", "CCO")
    assert get_docking_job(repository, job_id)["status"] == "queued"
    assert list_docking_jobs(repository, "default")[0]["id"] == job_id
    batch_id, batch_ids = submit_docking_batch(
        repository,
        "default",
        [{"name": "methanol", "smiles": "CO"}, {"name": "propane", "smiles": "CCC"}],
    )
    assert batch_id
    assert len(batch_ids) == 2
    claimed = repository.claim()
    assert claimed["id"] in {job_id, *batch_ids}
    repository.finish(claimed["id"], result={"score": -10.0})
    assert get_docking_job(repository, claimed["id"])["status"] == "completed"

    monkeypatch.setattr(worker, "execute", lambda job: {"workflow": "docking", "run": job["id"]})
    assert RDockDockingExecutor().execute({"id": "dock-1"})["workflow"] == "docking"


def test_md_repository_and_executor_adapters(monkeypatch, tmp_path):
    from app import worker
    from app.adapters.sqlite_md_repository import SQLiteMDRepository
    from app.adapters.md_executor import ASEMDExecutor
    from app.use_cases.md import submit_md, list_md_runs, get_md_run

    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    repository = SQLiteMDRepository()
    run_id = submit_md(repository, "default", "ethanol", "CCO", {"steps": 10})
    assert get_md_run(repository, run_id)["status"] == "queued"
    assert list_md_runs(repository, "default")[0]["id"] == run_id
    claimed = repository.claim()
    assert claimed["id"] == run_id
    repository.finish(run_id, result={"steps": 10, "frames": 2})
    assert get_md_run(repository, run_id)["status"] == "completed"

    monkeypatch.setattr(worker, "execute_md", lambda run: {"workflow": "md", "run": run["id"]})
    assert ASEMDExecutor().execute({"id": "md-1"})["workflow"] == "md"


def test_sqlite_calculator_repository_and_use_cases(monkeypatch, tmp_path):
    from app.adapters.sqlite_calculator_repository import SQLiteCalculatorRepository
    from app.use_cases.calculator import submit_calculator, list_calculator_runs, get_calculator_run

    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    repository = SQLiteCalculatorRepository()
    run_id = submit_calculator(
        repository,
        "default",
        "repository calculator",
        "3\nWater\nO 0 0 0\nH 0 0.757 0.586\nH 0 -0.757 0.586\n",
        {"engine": "xtb", "method": "GFN2-xTB", "basis": "none"},
    )
    assert get_calculator_run(repository, run_id)["status"] == "queued"
    assert list_calculator_runs(repository, "default")[0]["id"] == run_id
    claimed = repository.claim()
    assert claimed["id"] == run_id
    repository.finish(run_id, result={"engine": "xtb", "energy_ev": -137.97})
    assert get_calculator_run(repository, run_id)["status"] == "completed"


def test_external_calculator_catalog_and_submission(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    availability = client.get("/api/calculators")
    assert availability.status_code == 200
    assert availability.json()["available"] is True
    assert len(availability.json()["engines"]) < 40
    assert availability.json()["experimental_engines"] == []
    submitted_engine = availability.json()["engines"][0]
    schema = submitted_engine["schema"]
    model_payload = None
    if submitted_engine["id"] in {"mace_off", "mace_mp", "uma", "matgl", "mattersim",
                                  "orb", "nequip", "deepmd", "aimnet2", "aceff",
                                  "mlip", "lightaimd"}:
        model_payload = "bW9kZWw="
    mismatch = client.post(
        f"/api/projects/{client.get('/api/projects').json()[0]['id']}/calculator/runs",
        json={
            "name": "invalid method",
            "geometry_xyz": "1\nH\nH 0 0 0\n",
            "engine": submitted_engine["id"],
            "executable": "/bin/true",
            "method": "not-a-method",
            "basis": schema["bases"][0],
            "charge": 0,
            "multiplicity": 1,
            "nprocs": 1,
            "options": {},
            "model_b64": model_payload,
            "model_filename": "trusted.model" if model_payload else None,
        },
    )
    assert mismatch.status_code == 422
    assert "requires method" in mismatch.json()["detail"]
    project = client.get("/api/projects").json()[0]
    submitted = client.post(
        f"/api/projects/{project['id']}/calculator/runs",
        json={
            "name": "water pbe",
            "geometry_xyz": "3\nWater\nO 0 0 0\nH 0 0.757 0.586\nH 0 -0.757 0.586\n",
            "engine": submitted_engine["id"],
            "executable": "/bin/true",
            "method": schema["methods"][0],
            "basis": schema["bases"][0],
            "charge": 0,
            "multiplicity": 1,
            "nprocs": 1,
            "options": {},
            "model_b64": model_payload,
            "model_filename": "trusted.model" if model_payload else None,
        },
    )
    assert submitted.status_code == 202
    run_id = submitted.json()["id"]
    runs = client.get(f"/api/projects/{project['id']}/calculator/runs").json()
    assert len(runs) == 1
    assert runs[0]["id"] == run_id
    jobs.finish_calculator_run(
        run_id,
        result={
            "name": "water pbe",
            "workflow": "ASE single-point calculator",
            "engine": "orca",
            "energy_ev": -75.0,
            "limitations": ["Single-point energy only."],
        },
    )
    run = client.get(f"/api/calculator/runs/{run_id}")
    assert run.status_code == 200
    assert run.json()["result"]["energy_ev"] == -75.0
    result = client.get(f"/api/calculator/runs/{run_id}/result")
    assert result.status_code == 200
    assert "ASE single-point calculator" in result.text


def test_mep_viewer_controls_and_graphs_are_present():
    html = client.get("/static/index.html").text
    script = client.get("/static/app.js").text
    assert 'id="calculator-engine"' in html
    assert 'id="calculator-geometry"' in html
    assert 'id="run-calculator"' in html
    assert 'id="calculator-method"' in html
    assert 'id="calculator-basis"' in html
    assert 'id="calculator-option-fields"' in html
    assert "ASE single-point calculators" in html
    assert "refreshCalculatorRuns" in script
    assert "runCalculator" in script
    assert 'id="mep-reactant"' in html
    assert 'id="mep-product"' in html
    assert "short H-H bond" in html
    assert "stretched H-H bond" in html
    assert 'id="mep-model-label"' in html
    assert 'id="mep-xtb-method-label"' in html
    assert 'value="GFN2-xTB"' in html
    assert '<option value="orca">ORCA</option>' in html
    assert '<option value="openmm">OpenMM</option>' in html
    assert '<option value="amber">AMBER</option>' in html
    assert 'id="mep-numerical-fields"' in html
    assert 'id="mep-climb"' in html
    assert 'id="mep-energy-chart"' in html
    assert 'id="mep-convergence-chart"' in html
    assert 'id="mep-analysis-summary"' in html
    assert 'id="mep-image-analysis"' in html
    assert 'id="mep-energy-unit"' in html
    assert "drawMepEnergyChart" in script
    assert "drawMepConvergenceChart" in script
    assert "splitXyzFrames" in script
    assert "Validating NEB / CI-NEB inputs…" in script
    assert "/api/mep/runs/${runId}/frame/${frameIndex}/xyz" in script
    assert "mepFrameCache[frameIndex]" in script
    assert "mepViewer.addLine(" in script
    assert "let xyz = mepFrameCache[frameIndex]" in script
    assert "showMepRun(selectedMepRunId)" in script


def test_fep_state_is_declared_before_availability_initialization():
    script = client.get("/static/app.js").text
    assert "let fepEnabled = false;" in script
    assert "let fepTasks = [];" in script
    assert "let selectedFepPlanId = null;" in script
    assert "Fmax must be greater than zero" in script


def test_md_viewer_uses_explicit_frames_and_ready_status():
    html = client.get("/static/index.html").text
    script = client.get("/static/app.js").text
    assert 'id="md-play"' in html
    assert 'id="md-pause"' in html
    assert 'id="md-frame"' in html
    assert 'id="load-md-trajectory"' in html
    assert 'id="md-render-mode"' in html
    assert 'id="md-render-style"' in html
    assert 'id="md-energy-chart"' in html
    assert 'id="md-measurement-type"' in html
    assert 'mdViewer.removeAllModels()' in script
    assert 'showMdFrameSvg' in script
    assert '/frame/${frameIndex}/svg' in script
    assert 'Trajectory not loaded' in script
    assert 'async function loadMdTrajectory' in script
    assert 'await showMdFrameSvg(runId, frameIndex)' in script
    assert 'async function showMdFrameSvg' in script
    assert '/frame/${frameIndex}/svg' in script


def test_ci_workflow_is_test_only_and_scoped_to_main():
    from pathlib import Path

    workflow = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "tests.yml").read_text(
        encoding="utf-8"
    )
    assert "branches:\n      - main" in workflow
    assert "pull_request:" in workflow
    assert "gh pr merge" not in workflow
    assert "merge_queue" not in workflow
    assert "auto-merge" not in workflow


def test_local_deploy_health_check_accepts_account_required_api():
    from pathlib import Path

    deploy_script = Path(__file__).resolve().parents[1] / "scripts/deploy_to_oracle.sh"
    text = deploy_script.read_text()
    assert 'root_status=' in text
    assert 'api_status=' in text
    assert '[[ "$api_status" == "401" ]]' in text
    assert "from mace.calculators import MACECalculator" in text
    assert ".venv/bin/python -m pip install --disable-pip-version-check -e '.[md]'" in text
    assert "import mace_torch" not in text


def test_local_parity_scripts_cover_app_worker_and_account():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    setup = (root / "scripts" / "setup_local_parity.sh").read_text()
    run = (root / "scripts" / "run_local_parity.sh").read_text()
    assert ".venv-parity" in setup
    assert "$ROOT[mep]" in setup
    assert "$ROOT[calculators]" in setup
    assert "$ROOT[md]" in setup
    assert ".rdock-env" in setup
    assert 'MDK_LOCAL_ACCOUNT:-0' in run
    assert "MDK_ENABLE_LOCAL_JOBS=1" in run
    assert "app.main:app" in run
    assert "app.worker" in run
    assert "127.0.0.1:18764" in (root / "README.md").read_text()


def test_batch_results_controls_are_present():
    html = client.get("/static/index.html").text
    assert 'id="job-search"' in html
    assert 'id="job-status-filter"' in html
    assert 'id="job-sort"' in html
    assert 'id="export-batch-csv"' in html
    assert 'id="export-batch-json"' in html
    assert "DOCKING SCORE" in html
    assert ">ADMET<" in html


def test_job_history_includes_large_batches(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    compounds = [{"name": f"compound {i}", "smiles": "CCO"} for i in range(101)]
    response = client.post("/api/projects/default/docking/jobs", json={"compounds": compounds})
    assert response.status_code == 202
    history = client.get("/api/projects/default/jobs").json()
    assert len(history) == 101
    assert {job["id"] for job in history} == set(response.json()["job_ids"])


def test_old_jobs_are_preserved_in_default_project(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    with sqlite3.connect(tmp_path / "jobs.sqlite3") as db:
        db.execute("""CREATE TABLE jobs (id TEXT PRIMARY KEY, name TEXT NOT NULL,
                   smiles TEXT NOT NULL, status TEXT NOT NULL,
                   created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                   result TEXT, error TEXT)""")
        db.execute(
            "INSERT INTO jobs (id, name, smiles, status, result) VALUES (?, ?, ?, ?, ?)",
            ("old-job", "example", "CCO", "completed", json.dumps({"score": -3.2})),
        )
    for _ in range(2):
        response = client.get("/api/projects/default/jobs")
        assert response.status_code == 200
        assert response.json()[0]["id"] == "old-job"
        assert response.json()[0]["score"] == -3.2
    assert client.get("/api/docking/jobs/old-job").json()["project_id"] == "default"
    assert client.get("/api/docking/jobs/old-job").json()["target_id"] == "3sxr"


def test_target_projects_and_jobs_keep_their_target(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    projects = client.get("/api/projects").json()
    assert next(item for item in projects if item["id"] == "benchmark-egfr")["target_id"] == "egfr"
    response = client.post("/api/projects", json={"name": "EGFR", "target_id": "egfr"})
    assert response.status_code == 201
    project_id = response.json()["id"]
    assert response.json()["target_id"] == "egfr"
    assert client.post("/api/projects", json={"name": "bad", "target_id": "../../bad"}).status_code == 422
    batch = client.post(f"/api/projects/{project_id}/docking/jobs", json={
        "compounds": [{"name": "ethanol", "smiles": "CCO"}],
    }).json()
    job = jobs.claim_job()
    assert job["id"] == batch["job_ids"][0]
    assert job["target_id"] == "egfr"
    assert client.get(f"/api/docking/jobs/{job['id']}").json()["target_id"] == "egfr"
    assert client.get(f"/api/docking/jobs/{job['id']}/receptor").status_code == 404


def test_target_example_compounds_use_the_selected_source(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    compounds = tmp_path / "actives.ism"
    compounds.write_text("CCO 123 CHEMBL123\nCCC 456 CHEMBL456\n", encoding="utf-8")
    requested = []

    def input_file(target_id, filename):
        requested.append((target_id, filename))
        return compounds

    monkeypatch.setattr("app.targets.benchmark_input", input_file)
    response = client.get("/api/targets/egfr/example-compounds")
    assert response.status_code == 200
    assert response.json()["compounds"] == [
        {"name": "CHEMBL123", "smiles": "CCO"},
        {"name": "CHEMBL456", "smiles": "CCC"},
    ]
    assert requested == [("egfr", "actives_final.ism")]
    assert client.get("/api/targets/not-a-target/example-compounds").status_code == 404


def test_analysis_reports_selected_reference_target():
    response = client.post("/api/analysis", json={
        "compounds": [{"name": "ethanol", "smiles": "CCO"}], "target_id": "egfr",
    })
    assert response.status_code == 200
    assert "EGFR" in response.json()["target"]
    assert client.post("/api/analysis", json={
        "compounds": [{"name": "ethanol", "smiles": "CCO"}], "target_id": "missing",
    }).status_code == 422


def custom_target_payload():
    ligand = Chem.AddHs(Chem.MolFromSmiles("CCO"))
    assert AllChem.EmbedMolecule(ligand, randomSeed=42) == 0
    return {
        "name": "Custom receptor",
        "receptor": "ATOM      1  CA  ALA A   1       0.000   0.000   0.000  1.00  0.00           C\nEND\n",
        "receptor_format": "pdb",
        "ligand": Chem.MolToMolBlock(ligand) + "\n$$$$\n",
        "ligand_format": "sdf",
        "preparation": "automatic",
        "chain": "A",
    }


def test_custom_target_project_and_jobs_are_persistent_and_local(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    payload = custom_target_payload()
    monkeypatch.delenv("MDK_ENABLE_LOCAL_JOBS", raising=False)
    assert client.post("/api/targets/custom", json=payload).status_code == 503
    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    response = client.post("/api/targets/custom", json=payload)
    assert response.status_code == 201
    target_id = response.json()["id"]
    assert target_id in [target["id"] for target in client.get("/api/targets").json()]
    assert client.get(f"/api/targets/{target_id}/input/receptor").text == payload["receptor"]
    project = client.post("/api/projects", json={"name": "Custom", "target_id": target_id}).json()
    batch = client.post(f"/api/projects/{project['id']}/docking/jobs", json={
        "compounds": [{"name": "ethanol", "smiles": "CCO"}] * 9,
    })
    assert batch.status_code == 202
    assert jobs.claim_job()["target_id"] == target_id
    assert client.post("/api/analysis", json={
        "target_id": target_id, "compounds": [{"name": "ethanol", "smiles": "CCO"}],
    }).status_code == 200
    monkeypatch.delenv("MDK_ENABLE_LOCAL_JOBS")
    assert target_id not in [target["id"] for target in client.get("/api/targets").json()]
    assert client.get(f"/api/targets/{target_id}/input/receptor").status_code == 503


def test_public_custom_target_size_limit_counts_combined_utf8_bytes(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    monkeypatch.setenv("MDK_PUBLIC_ORIGIN", "https://dock.example")
    payload = custom_target_payload()
    size = len(payload["receptor"].encode("utf-8")) + len(payload["ligand"].encode("utf-8"))
    monkeypatch.setattr("app.main.MAX_PUBLIC_TARGET_BYTES", size, raising=False)

    assert client.post("/api/targets/custom", json=payload).status_code == 201
    oversized = {**payload, "receptor": payload["receptor"] + "é"}
    assert client.post("/api/targets/custom", json=oversized).status_code == 413
    monkeypatch.delenv("MDK_PUBLIC_ORIGIN")
    assert client.post("/api/targets/custom", json=oversized).status_code == 201


def test_public_validation_errors_do_not_echo_invalid_unicode(monkeypatch):
    monkeypatch.setenv("MDK_PUBLIC_ORIGIN", "https://dock.example")
    invalid = {**custom_target_payload(), "receptor": "\ud800"}
    response = client.post(
        "/api/targets/custom",
        content=json.dumps(invalid),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422
    assert response.json()["detail"][0]["type"] == "string_unicode"
    assert "input" not in response.json()["detail"][0]


def test_custom_target_rejects_bad_inputs_and_accepts_prepared_mol2(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    payload = custom_target_payload()
    assert client.post("/api/targets/custom", json={**payload, "chain": "Z"}).status_code == 422
    assert client.post("/api/targets/custom", json={**payload, "ligand": "invalid"}).status_code == 422
    ligand_2d = Chem.MolFromSmiles("CCO")
    AllChem.Compute2DCoords(ligand_2d)
    assert client.post("/api/targets/custom", json={
        **payload, "ligand": Chem.MolToMolBlock(ligand_2d) + "\n$$$$\n",
    }).status_code == 422
    prepared = {
        **payload, "receptor": "@<TRIPOS>MOLECULE\nreceptor\n@<TRIPOS>ATOM\n",
        "receptor_format": "mol2", "preparation": "prepared", "chain": None,
    }
    response = client.post("/api/targets/custom", json=prepared)
    assert response.status_code == 201
    assert response.json()["receptor_format"] == "mol2"
