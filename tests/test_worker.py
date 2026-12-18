import pytest

pytest.importorskip("openmm")
pytest.importorskip("pdbfixer")

from app import worker
from rdkit import Chem
from rdkit.Chem import AllChem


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


def test_redocking_rmsd_uses_receptor_frame_and_only_matches_reference():
    reference = Chem.AddHs(Chem.MolFromSmiles("CCO"))
    assert AllChem.EmbedMolecule(reference, randomSeed=42) == 0
    pose = Chem.Mol(reference)
    for atom in range(pose.GetNumAtoms()):
        position = pose.GetConformer().GetAtomPosition(atom)
        position.x += 5
        pose.GetConformer().SetAtomPosition(atom, position)
    assert worker.redocking_rmsd(pose, reference) == pytest.approx(5.0)
    assert worker.redocking_rmsd(Chem.MolFromSmiles("CCN"), reference) is None


def test_batch_reference_preserves_the_selected_target(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    files = ("receptor.mol2", "reference.sd", "system.prm", "source-receptor.pdb", "source-ligand.mol2")
    prepared = []

    def prepare(target_id, workdir):
        prepared.append(target_id)
        for name in files:
            (workdir / name).write_text(f"{target_id} {name}")

    monkeypatch.setattr(worker, "prepare_benchmark_reference", prepare)
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    job = {"batch_id": "b" * 32, "target_id": "egfr"}
    worker.use_batch_reference(job, first)
    worker.use_batch_reference(job, second)
    assert prepared == ["egfr"]
    assert all((first / name).read_bytes() == (second / name).read_bytes() for name in files)


def test_tool_warnings_preserve_model_error_detail():
    output = "normal output\n**WARNING** RBT_MODEL_ERROR at source\nO3\x00 makes too few bonds\n"
    assert worker.tool_warnings(output) == [
        "**WARNING** RBT_MODEL_ERROR at source: O3 makes too few bonds"
    ]


def test_unsupported_rdock_atom_type_fails(monkeypatch, tmp_path):
    class Completed:
        returncode = 0
        stdout = "RbtMOL2FileSource: WARNING Undefined Tripos type for UNK:ZN\n"
        stderr = ""

    monkeypatch.setattr(worker.subprocess, "run", lambda *args, **kwargs: Completed())
    with pytest.raises(RuntimeError, match="does not recognize an atom type"):
        worker.run_tool(["rbcavity"], tmp_path, "cavity.log")


def test_zinc_receptor_requires_specialized_preparation(monkeypatch, tmp_path):
    receptor = tmp_path / "input.pdb"
    receptor.write_text("HETATM    1 ZN    ZN A   1       0.000   0.000   0.000  1.00  0.00          ZN\nEND\n")
    ligand = tmp_path / "input.mol2"
    ligand.write_text("reference")
    monkeypatch.setattr(
        worker.targets, "benchmark_input",
        lambda target_id, filename: receptor if filename == "receptor.pdb" else ligand,
    )
    workdir = tmp_path / "job"
    workdir.mkdir()
    with pytest.raises(RuntimeError, match="contains zinc"):
        worker.prepare_benchmark_reference("cah2", workdir)
