from fastapi.testclient import TestClient

from app.main import app
from app import jobs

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
    assert "no docking performed" in result["target"]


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
    too_many = [{"name": "ethanol", "smiles": "CCO"}] * 9
    assert client.post("/api/analysis", json={"compounds": too_many}).status_code == 422


def test_example_page_and_reference_structure_are_served():
    assert client.get("/").status_code == 200
    pdb = client.get("/static/3sxr.pdb")
    assert pdb.status_code == 200
    assert "1N1" in pdb.text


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


def test_local_docking_rejects_mixtures_and_caps_queue(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_ENABLE_LOCAL_JOBS", "1")
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    payload = {"compound": {"name": "Salt", "smiles": "[Na+].[Cl-]"}}
    assert client.post("/api/docking/jobs", json=payload).status_code == 422
    payload = {"compound": {"name": "Ethanol", "smiles": "CCO"}}
    for _ in range(5):
        assert client.post("/api/docking/jobs", json=payload).status_code == 202
    assert client.post("/api/docking/jobs", json=payload).status_code == 429


def test_interrupted_jobs_fail_without_affecting_queued_jobs(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    running = jobs.create_job("first", "CCO")
    queued = jobs.create_job("second", "CCC")
    assert jobs.claim_job()["id"] == running
    jobs.fail_interrupted_jobs()
    assert jobs.get_job(running)["status"] == "failed"
    assert jobs.get_job(queued)["status"] == "queued"
