from fastapi.testclient import TestClient

from app.main import app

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
