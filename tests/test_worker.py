import pytest

pytest.importorskip("openmm")
pytest.importorskip("pdbfixer")

from app import worker


def test_batch_reference_is_reused_and_incomplete_cache_is_rebuilt(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    batch_id = "a" * 32
    batchdir = tmp_path / "batches" / batch_id
    batchdir.mkdir(parents=True)
    (batchdir / "receptor.mol2").write_text("incomplete")
    files = ("receptor.mol2", "reference.sd", "system.prm")
    preparations = []

    def prepare(workdir):
        preparations.append(workdir)
        for name in files:
            (workdir / name).write_text(f"prepared {name}")

    monkeypatch.setattr(worker, "prepare_reference", prepare)
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    worker.use_batch_reference({"batch_id": batch_id}, first)
    worker.use_batch_reference({"batch_id": batch_id}, second)
    assert preparations == [first]
    assert [(first / name).read_bytes() for name in files] == [
        (second / name).read_bytes() for name in files
    ]


def test_batch_reference_rejects_bad_identifiers(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    with pytest.raises(ValueError, match="Invalid batch identifier"):
        worker.use_batch_reference({"batch_id": "../bad"}, tmp_path)
