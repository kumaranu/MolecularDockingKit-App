import sqlite3
import subprocess
import sys
import time
import json

import pytest

pytest.importorskip("openmm")
pytest.importorskip("pdbfixer")

from app import jobs, worker
from rdkit import Chem
from rdkit.Chem import AllChem


@pytest.fixture
def worker_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path / "legacy"))
    monkeypatch.setattr(sys, "argv", ["worker", "--once"])
    monkeypatch.setattr(worker.shutil, "which", lambda binary: "/usr/bin/tool")
    rdock_data = tmp_path / "rdock" / "data"
    rdock_data.mkdir(parents=True)
    (rdock_data / "RbtElements.dat").touch()
    monkeypatch.setenv("RBT_ROOT", str(rdock_data.parent))


def test_account_worker_waits_for_workspace_owner(monkeypatch, tmp_path, worker_environment):
    account = tmp_path / "account"
    monkeypatch.setenv("MDK_LOCAL_ACCOUNT", "1")
    monkeypatch.setenv("MDK_ACCOUNT_DATA_DIR", str(account))

    worker.main()
    assert not (account / "jobs.sqlite3").exists()

    (account / "account.sqlite3").touch()
    worker.main()
    assert not (account / "jobs.sqlite3").exists()
    with sqlite3.connect(account / "account.sqlite3") as db:
        db.execute("CREATE TABLE owner (singleton INTEGER PRIMARY KEY, subject TEXT NOT NULL)")
    worker.main()
    assert not (account / "jobs.sqlite3").exists()
    with sqlite3.connect(account / "account.sqlite3") as db:
        db.execute("INSERT INTO owner VALUES (1, 'first')")
    worker.main()
    assert (account / "jobs.sqlite3").exists()


def test_account_worker_resumes_after_first_sign_in(monkeypatch, tmp_path, worker_environment):
    account = tmp_path / "account"
    monkeypatch.setenv("MDK_LOCAL_ACCOUNT", "1")
    monkeypatch.setenv("MDK_ACCOUNT_DATA_DIR", str(account))
    monkeypatch.setattr(sys, "argv", ["worker"])
    sleeps = []

    class StopPolling(Exception):
        pass

    def sleep(_seconds):
        sleeps.append(1)
        if len(sleeps) == 1:
            assert not (account / "jobs.sqlite3").exists()
            with sqlite3.connect(account / "account.sqlite3") as db:
                db.execute("CREATE TABLE owner (singleton INTEGER PRIMARY KEY, subject TEXT NOT NULL)")
                db.execute("INSERT INTO owner VALUES (1, 'first')")
        else:
            assert (account / "jobs.sqlite3").exists()
            raise StopPolling

    monkeypatch.setattr(worker.time, "sleep", sleep)
    with pytest.raises(StopPolling):
        worker.main()
    assert len(sleeps) == 2


def test_local_worker_still_initializes_without_an_account(monkeypatch, tmp_path, worker_environment):
    monkeypatch.delenv("MDK_LOCAL_ACCOUNT", raising=False)
    worker.main()
    assert (tmp_path / "legacy" / "jobs.sqlite3").exists()


def test_account_worker_processes_workspaces_in_turn(monkeypatch, tmp_path, worker_environment):
    account = tmp_path / "account"
    account.mkdir()
    monkeypatch.setenv("MDK_LOCAL_ACCOUNT", "1")
    monkeypatch.setenv("MDK_ACCOUNT_DATA_DIR", str(account))
    monkeypatch.setattr(sys, "argv", ["worker"])
    with sqlite3.connect(account / "account.sqlite3") as db:
        db.execute("CREATE TABLE owner (singleton INTEGER PRIMARY KEY, subject TEXT NOT NULL)")
        db.execute("INSERT INTO owner VALUES (1, 'first')")
    other = "a" * 64
    jobs.account_workspace_dir(other).mkdir(mode=0o700, parents=True)
    with jobs.account_workspace("owner"):
        owner_first = jobs.create_job("first", "CCO")
        owner_second = jobs.create_job("second", "CCC")
    with jobs.account_workspace(other):
        other_job = jobs.create_job("other", "CCO")
    processed = []

    def execute(job):
        processed.append(job["id"])
        return {"score": -1}

    class StopPolling(Exception):
        pass

    def sleep(_seconds):
        raise StopPolling

    monkeypatch.setattr(worker, "execute", execute)
    monkeypatch.setattr(worker.time, "sleep", sleep)
    with pytest.raises(StopPolling):
        worker.main()
    assert processed == [owner_first, other_job, owner_second]
    with jobs.account_workspace(other):
        assert jobs.get_job(other_job)["status"] == "completed"
        assert jobs.get_job(owner_first) is None


def test_account_worker_recovers_interrupted_jobs_in_each_workspace(monkeypatch, tmp_path, worker_environment):
    account = tmp_path / "account"
    account.mkdir()
    monkeypatch.setenv("MDK_LOCAL_ACCOUNT", "1")
    monkeypatch.setenv("MDK_ACCOUNT_DATA_DIR", str(account))
    with sqlite3.connect(account / "account.sqlite3") as db:
        db.execute("CREATE TABLE owner (singleton INTEGER PRIMARY KEY, subject TEXT NOT NULL)")
        db.execute("INSERT INTO owner VALUES (1, 'first')")
    other = "a" * 64
    jobs.account_workspace_dir(other).mkdir(mode=0o700, parents=True)
    with jobs.account_workspace("owner"):
        owner_job = jobs.create_job("owner", "CCO")
        jobs.claim_job()
    with jobs.account_workspace(other):
        other_job = jobs.create_job("other", "CCO")
        jobs.claim_job()
    worker.main()
    with jobs.account_workspace("owner"):
        assert jobs.get_job(owner_job)["status"] == "failed"
    with jobs.account_workspace(other):
        assert jobs.get_job(other_job)["status"] == "failed"


def test_job_timeout_stops_process_group(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("MDK_LOCAL_ACCOUNT", raising=False)
    started = tmp_path / "child-started"
    marker = tmp_path / "child-finished"
    original_popen = subprocess.Popen
    script = (
        "import subprocess, sys, time; "
        "subprocess.Popen([sys.executable, '-c', "
        "'import pathlib, sys, time; pathlib.Path(sys.argv[1]).touch(); "
        "time.sleep(2); pathlib.Path(sys.argv[2]).touch()', sys.argv[1], sys.argv[2]]); "
        "time.sleep(10)"
    )

    def run_sleeping_job(_command, **kwargs):
        return original_popen([sys.executable, "-c", script, str(started), str(marker)], **kwargs)

    monkeypatch.setattr(worker.subprocess, "Popen", run_sleeping_job)
    with pytest.raises(subprocess.TimeoutExpired):
        worker.execute_with_timeout({"id": "test"}, "owner", 1)
    assert started.exists()
    time.sleep(1.2)
    assert not marker.exists()


def test_job_subprocess_reports_failure(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("MDK_LOCAL_ACCOUNT", raising=False)
    original_temporary_file = worker.tempfile.TemporaryFile
    result_directories = []

    def temporary_file(*args, **kwargs):
        result_directories.append(kwargs.get("dir"))
        return original_temporary_file(*args, **kwargs)

    monkeypatch.setattr(worker.tempfile, "TemporaryFile", temporary_file)
    with pytest.raises(RuntimeError, match="Unknown docking target"):
        worker.execute_with_timeout({"id": "test", "target_id": "missing"}, "owner", 30)
    assert result_directories == [tmp_path]


def test_worker_timeout_marks_job_failed(monkeypatch, worker_environment):
    monkeypatch.setenv("MDK_JOB_TIMEOUT_SECONDS", "1800")
    job_id = jobs.create_job("test", "CCO")

    def timeout(job, workspace, seconds):
        assert job["id"] == job_id
        assert workspace == "owner"
        assert seconds == 1800
        raise subprocess.TimeoutExpired("job", seconds)

    monkeypatch.setattr(worker, "execute_with_timeout", timeout)
    worker.main()
    job = jobs.get_job(job_id)
    assert job is not None
    assert job["status"] == "failed"
    assert "1800-second time limit" in job["error"]


@pytest.mark.parametrize("value", ["0", "-1", "invalid"])
def test_worker_rejects_invalid_job_timeout(monkeypatch, worker_environment, value):
    monkeypatch.setenv("MDK_JOB_TIMEOUT_SECONDS", value)
    with pytest.raises(SystemExit):
        worker.main()


@pytest.mark.parametrize("name", [
    "MDK_JOB_CPU_SECONDS",
    "MDK_JOB_MAX_RSS_MB",
    "MDK_JOB_MAX_OUTPUT_MB",
])
@pytest.mark.parametrize("value", ["0", "-1", "invalid"])
def test_worker_rejects_invalid_resource_limits(monkeypatch, worker_environment, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(SystemExit):
        worker.main()


def test_apply_job_resource_limits_sets_configured_limits(monkeypatch):
    monkeypatch.setenv("MDK_JOB_CPU_SECONDS", "900")
    monkeypatch.setenv("MDK_JOB_MAX_RSS_MB", "2048")
    monkeypatch.setenv("MDK_JOB_MAX_OUTPUT_MB", "50")
    calls = []
    monkeypatch.setattr(
        worker.resource,
        "setrlimit",
        lambda resource_type, limits: calls.append((resource_type, limits)),
    )
    worker.apply_job_resource_limits()
    assert worker.resource.RLIMIT_CPU in [call[0] for call in calls]
    assert (worker.resource.RLIMIT_CPU, (900, 900)) in calls
    assert (worker.resource.RLIMIT_AS, (2048 * 1024 * 1024, 2048 * 1024 * 1024)) in calls
    assert (worker.resource.RLIMIT_FSIZE, (50 * 1024 * 1024, 50 * 1024 * 1024)) in calls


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


def test_execute_mep_creates_path_and_energy_profile(monkeypatch, tmp_path):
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
    assert "image" in result["energies_csv"]
    assert result["path_xyz"].count("Hydrogen") + result["path_xyz"].count("H") >= 5
    assert result["highest_image"] >= 0
    assert set(result["output_sha256"]) == {"path_xyz", "energies_csv", "metadata"}


def test_execute_md_creates_provenance_and_trajectory(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    run = {
        "id": "m" * 32,
        "name": "ethanol",
        "smiles": "CCO",
        "config": json.dumps({
            "steps": 4,
            "timestep_fs": 0.5,
            "temperature_k": 300,
            "friction_per_fs": 0.01,
            "sample_interval": 2,
            "seed": 42,
        }),
    }
    result = worker.execute_md(run)
    assert result["workflow"] == "isolated-molecule Langevin MD"
    assert result["trajectory_frames"] >= 3
    assert "potential_energy_ev" in result["energies_csv"]
    assert "MD5" not in result["final_sdf"]
    assert result["trajectory_sdf"].count("$$$$") >= 3
    assert set(result["output_sha256"]) == {
        "trajectory_sdf",
        "final_sdf",
        "energies_csv",
    }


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


def test_qsar_dataset_validation(tmp_path):
    from app.qsar import validate_dataset

    dataset = tmp_path / "qsar.csv"
    dataset.write_text(
        "smiles,label\n"
        "CCO,0\n"
        "CCC,1\n"
        "not-smiles,1\n",
        encoding="utf-8",
    )
    report = validate_dataset(dataset)
    assert report["status"] == "needs_review"
    assert report["parsed_count"] == 2
    assert report["failure_count"] == 1
    assert report["task_type"] == "classification"
    assert report["duplicate_canonical_smiles_count"] == 0


def test_qsar_random_and_scaffold_splits_are_disjoint():
    from app.qsar_splits import random_split, scaffold_split

    smiles = ["CCO", "CCC", "CCCO", "c1ccccc1", "c1ccccc1CC"]
    random = random_split(smiles, 0.4, 42)
    scaffold = scaffold_split(smiles, 0.4, 42)
    for split in (random, scaffold):
        assert set(split["train_indices"]).isdisjoint(split["test_indices"])
        assert set(split["train_indices"]) | set(split["test_indices"]) == set(range(len(smiles)))


def test_qsar_regression_and_classification_metrics():
    from app.qsar_metrics import binary_classification_metrics, regression_metrics

    regression = regression_metrics([1.0, 2.0, 3.0], [1.0, 2.0, 2.5])
    assert regression["rmse"] == pytest.approx((0.25 / 3) ** 0.5)
    classification = binary_classification_metrics([1, 0, 1, 0], [0.9, 0.1, 0.4, 0.8])
    assert classification["accuracy"] == 0.5
    assert classification["tp"] == 1
    assert classification["tn"] == 1


def test_rbdock_command_uses_explicit_docking_seed():
    assert worker.rbdock_command(12345)[-2:] == ["-s", "12345"]
    assert "-s" not in worker.rbdock_command(None)


def test_screening_metrics_perfect_ranking():
    from scripts.calculate_screening_metrics import calculate

    report = calculate([1, 1, 0, 0], [-20.0, -15.0, -10.0, -5.0])
    assert report["roc_auc"] == pytest.approx(1.0)
    assert report["enrichment_factor_5pct"] == pytest.approx(2.0)
    assert report["bedroc"] == pytest.approx(1.0)
    assert report["active_count"] == 2
    assert report["decoy_count"] == 2


def test_ligand_audit_reports_invalid_duplicates_and_disconnected(monkeypatch, tmp_path):
    from scripts.audit_ligands import audit_ligands

    report = audit_ligands(["CCO molecule-a", "[invalid invalid", "CC.O water"])
    assert report["parsed_count"] == 2
    assert report["failed_count"] == 1
    assert report["disconnected_count"] == 1


def test_redocking_pilot_summary_counts_failures_and_rmsd(monkeypatch):
    from scripts.run_3sxr_redocking_pilot import summarize

    runs = [
        {"status": "completed", "result": {"redocking": {"heavy_atom_rmsd_angstrom": 1.25}}},
        {"status": "completed", "result": {"redocking": {"heavy_atom_rmsd_angstrom": 1.75}}},
        {"status": "failed", "error": "tool unavailable"},
    ]
    assert summarize(runs) == {
        "run_count": 3,
        "completed_count": 2,
        "failed_count": 1,
        "redocking_rmsd_count": 2,
        "mean_heavy_atom_rmsd_angstrom": pytest.approx(1.5),
        "median_heavy_atom_rmsd_angstrom": pytest.approx(1.5),
        "minimum_heavy_atom_rmsd_angstrom": pytest.approx(1.25),
        "maximum_heavy_atom_rmsd_angstrom": pytest.approx(1.75),
        "success_threshold_angstrom": 2.0,
        "successful_redocking_count": 2,
        "success_rate": 1.0,
    }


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


def test_openbabel_warning_is_logged_without_blocking(monkeypatch, tmp_path):
    class Completed:
        returncode = 0
        stdout = "Warning: review this conversion"
        stderr = ""

    monkeypatch.setattr(worker.subprocess, "run", lambda *args, **kwargs: Completed())
    worker.run_tool(["obabel"], tmp_path, "reference.log")
    assert "Warning: review this conversion" in (tmp_path / "reference.log").read_text()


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


def test_custom_prepared_receptor_and_reference_are_preserved_across_batch(monkeypatch, tmp_path):
    monkeypatch.setenv("MDK_DATA_DIR", str(tmp_path))
    ligand = Chem.AddHs(Chem.MolFromSmiles("CCO"))
    assert AllChem.EmbedMolecule(ligand, randomSeed=42) == 0
    sdf = Chem.MolToMolBlock(ligand) + "\n$$$$\n"
    receptor = "@<TRIPOS>MOLECULE\nprepared receptor\n@<TRIPOS>ATOM\n"
    target_id = jobs.create_custom_target("custom", receptor, "mol2", sdf, "sdf", "prepared", None)
    calls = []

    def convert(command, workdir, log_name):
        calls.append(command)
        (workdir / "reference.sd").write_text(sdf)
        (workdir / log_name).write_text("Warning: review this conversion")

    monkeypatch.setattr(worker, "run_tool", convert)
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    job = {"batch_id": "c" * 32, "target_id": target_id}
    worker.use_batch_reference(job, first)
    worker.use_batch_reference(job, second)
    assert calls == [["obabel", "source-ligand.sdf", "-O", "reference.sd", "-h"]]
    for path in (first, second):
        assert (path / "receptor.mol2").read_text() == receptor
        assert (path / "source-receptor.mol2").read_text() == receptor
        assert (path / "source-ligand.sdf").read_text() == sdf
        assert "Warning: review this conversion" in (path / "reference.log").read_text()


def test_custom_automatic_preparation_selects_chain(monkeypatch, tmp_path):
    lines = [
        line for line in worker.REFERENCE.read_text().splitlines()
        if line.startswith("ATOM  ") and line[21:22] == "A"
    ]
    other_chain = lines[0][:21] + "B" + lines[0][22:]
    ligand = Chem.AddHs(Chem.MolFromSmiles("CCO"))
    assert AllChem.EmbedMolecule(ligand, randomSeed=42) == 0
    sdf = Chem.MolToMolBlock(ligand) + "\n$$$$\n"
    target = {
        "receptor": "\n".join([*lines, other_chain, "END"]) + "\n",
        "receptor_format": "pdb", "ligand": sdf, "ligand_format": "sdf",
        "preparation": "automatic", "chain": "A",
    }

    def convert(command, workdir, log_name):
        if log_name == "reference.log":
            (workdir / "reference.sd").write_text(sdf)

    monkeypatch.setattr(worker, "run_tool", convert)
    worker.prepare_custom_reference(target, tmp_path)
    selected = (tmp_path / "source-receptor.pdb").read_text().splitlines()
    assert all(line[21:22] == "A" for line in selected if line.startswith("ATOM  "))
    assert (tmp_path / "receptor_fixed.pdb").is_file()
