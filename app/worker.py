"""Single-machine worker for the unvalidated 3SXR docking example."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import logging
import math
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from openmm.app import PDBFile
from pdbfixer import PDBFixer
from rdkit import Chem, rdBase
from rdkit.Chem import AllChem

from app import jobs

REFERENCE = jobs.ROOT / "static" / "3sxr.pdb"
logger = logging.getLogger(__name__)
SYSTEM = """RBT_PARAMETER_FILE_V1.00
TITLE 3SXR_EXPERIMENTAL
RECEPTOR_FILE receptor.mol2
RECEPTOR_FLEX 3.0
SECTION MAPPER
    SITE_MAPPER RbtLigandSiteMapper
    REF_MOL reference.sd
    RADIUS 6.0
    SMALL_SPHERE 1.0
    MIN_VOLUME 100
    MAX_CAVITIES 1
    VOL_INCR 0.0
    GRIDSTEP 0.5
END_SECTION
SECTION CAVITY
    SCORING_FUNCTION RbtCavityGridSF
    WEIGHT 1.0
END_SECTION
"""


def run_tool(command: list[str], workdir: Path, log_name: str) -> None:
    completed = subprocess.run(
        command, cwd=workdir, capture_output=True, text=True, timeout=300, check=False
    )
    output = completed.stdout + "\n" + completed.stderr
    (workdir / log_name).write_text(output, encoding="utf-8")
    if completed.returncode:
        raise RuntimeError(f"{command[0]} failed (exit {completed.returncode}); see {log_name}.")
    if command[0] == "obabel" and "warning" in output.lower():
        raise RuntimeError(f"Open Babel reported a preparation warning; see {log_name}.")


def prepare_reference(workdir: Path) -> None:
    lines = REFERENCE.read_text(encoding="utf-8").splitlines()
    protein = [line for line in lines if line.startswith("ATOM  ") and line[21:22] == "A"]
    reference = [
        line for line in lines
        if line.startswith("HETATM") and line[17:20] == "1N1" and line[21:22] == "A"
    ]
    if not protein or len(reference) != 33:
        raise RuntimeError("The bundled 3SXR chain A or reference ligand is incomplete.")
    (workdir / "receptor.pdb").write_text("\n".join(protein) + "\nEND\n", encoding="utf-8")
    (workdir / "reference.pdb").write_text("\n".join(reference) + "\nEND\n", encoding="utf-8")

    fixer = PDBFixer(filename=str(workdir / "receptor.pdb"))
    fixer.findMissingResidues()
    if fixer.missingResidues:
        raise RuntimeError("Receptor has missing residues; manual preparation is required.")
    fixer.findNonstandardResidues()
    if fixer.nonstandardResidues:
        raise RuntimeError("Receptor has nonstandard residues; manual preparation is required.")
    fixer.findMissingAtoms()
    if fixer.missingAtoms:
        raise RuntimeError("Receptor has missing atoms; manual preparation is required.")
    fixer.addMissingAtoms()
    fixer.addMissingHydrogens(7.4)
    with (workdir / "receptor_fixed.pdb").open("w", encoding="utf-8") as file:
        PDBFile.writeFile(fixer.topology, fixer.positions, file, keepIds=True)

    run_tool(["obabel", "receptor_fixed.pdb", "-O", "receptor.mol2"], workdir, "receptor.log")
    run_tool(["obabel", "reference.pdb", "-O", "reference.sd", "-h"], workdir, "reference.log")
    (workdir / "system.prm").write_text(SYSTEM, encoding="utf-8")


def use_batch_reference(job: dict, workdir: Path) -> None:
    batch_id = job.get("batch_id")
    if batch_id is None:
        prepare_reference(workdir)
        return
    if not re.fullmatch(r"[0-9a-f]{32}", batch_id):
        raise ValueError("Invalid batch identifier.")
    batchdir = jobs.data_dir() / "batches" / batch_id
    files = ("receptor.mol2", "reference.sd", "system.prm")
    if (batchdir / "ready").is_file():
        for name in files:
            shutil.copyfile(batchdir / name, workdir / name)
        return
    prepare_reference(workdir)
    batchdir.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name in files:
        shutil.copyfile(workdir / name, batchdir / name)
    (batchdir / "ready").write_text("prepared\n", encoding="utf-8")


def execute(job: dict) -> dict:
    workdir = jobs.data_dir() / "jobs" / job["id"]
    workdir.mkdir(mode=0o700, parents=True, exist_ok=False)
    use_batch_reference(job, workdir)

    mol = Chem.MolFromSmiles(job["smiles"])
    if mol is None:
        raise ValueError("Invalid SMILES.")
    mol = Chem.AddHs(mol)
    if AllChem.EmbedMolecule(mol, randomSeed=42) != 0:
        raise ValueError("Could not generate a 3D conformer for this compound.")
    if not AllChem.MMFFHasAllMoleculeParams(mol):
        raise ValueError("MMFF parameters are unavailable for this compound.")
    if AllChem.MMFFOptimizeMolecule(mol, maxIters=2000) != 0:
        raise ValueError("The input conformer did not converge during MMFF optimization.")
    mol.SetProp("_Name", job["name"])
    writer = Chem.SDWriter(str(workdir / "input.sd"))
    try:
        writer.write(mol)
    finally:
        writer.close()

    run_tool(["rbcavity", "-r", "system.prm", "-W"], workdir, "cavity.log")
    run_tool(
        ["rbdock", "-i", "input.sd", "-o", "pose", "-r", "system.prm", "-p", "dock.prm", "-n", "1"],
        workdir, "docking.log",
    )
    pose_path = workdir / "pose.sd"
    if not pose_path.is_file():
        raise RuntimeError("rDock did not produce a pose.")
    poses = [pose for pose in Chem.SDMolSupplier(str(pose_path)) if pose is not None]
    if len(poses) != 1 or not poses[0].HasProp("SCORE"):
        raise RuntimeError("rDock output did not contain exactly one valid scored pose.")
    score = float(poses[0].GetProp("SCORE"))
    if not math.isfinite(score):
        raise RuntimeError("rDock returned a non-finite score.")
    docking_log = (workdir / "docking.log").read_text(encoding="utf-8")
    seed = re.search(r"RANDOM_NUMBER_SEED:\s*(\d+)", docking_log)
    return {
        "name": job["name"],
        "smiles": job["smiles"],
        "score": score,
        "pose_sdf": pose_path.read_text(encoding="utf-8"),
        "target": "3SXR chain A",
        "reference_ligand": "1N1, chain A; used to define the cavity",
        "settings": {
            "docking_runs": 1,
            "conformer_seed": 42,
            "docking_seed": int(seed.group(1)) if seed else "not recorded",
            "receptor_protonation_pH": 7.4,
            "cavity_radius_angstrom": 6.0,
            "protocol": "rDock dock.prm",
        },
        "versions": {
            "rdkit": rdBase.rdkitVersion,
            "rdock_executable": poses[0].GetProp("Rbt.Executable") if poses[0].HasProp("Rbt.Executable") else "not recorded",
            "rdock_library": poses[0].GetProp("Rbt.Library") if poses[0].HasProp("Rbt.Library") else "not recorded",
        },
        "input_sha256": {
            "receptor_mol2": hashlib.sha256((workdir / "receptor.mol2").read_bytes()).hexdigest(),
            "reference_ligand_sd": hashlib.sha256((workdir / "reference.sd").read_bytes()).hexdigest(),
        },
        "limitations": [
            "Experimental unvalidated setup; not evidence of binding, efficacy, or safety.",
            "One stochastic docking run is not a validated screening protocol.",
            "Receptor and ligand protonation and preparation require scientific review.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="Process at most one queued job.")
    args = parser.parse_args()
    for binary in ("obabel", "rbcavity", "rbdock"):
        if not shutil.which(binary):
            parser.error(f"{binary} not found on PATH; activate the docking environment.")
    root = os.environ.get("RBT_ROOT")
    if not root or not (Path(root) / "data" / "RbtElements.dat").is_file():
        parser.error("RBT_ROOT is not configured; activate the docking environment.")
    os.environ.setdefault("OPENMM_CPU_THREADS", "1")
    jobs.data_dir().mkdir(mode=0o700, parents=True, exist_ok=True)
    with (jobs.data_dir() / "worker.lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error("A local worker is already running for this data directory.")
        jobs.fail_interrupted_jobs()
        print("Local docking worker ready.", flush=True)
        while True:
            job = jobs.claim_job()
            if job:
                print(f"Running job {job['id']}.", flush=True)
                try:
                    result = execute(job)
                except Exception as exc:
                    logger.exception("Docking job %s failed", job["id"])
                    jobs.finish_job(job["id"], error=str(exc) or type(exc).__name__)
                else:
                    jobs.finish_job(job["id"], result=result)
                    print(f"Job {job['id']} completed.", flush=True)
            if args.once:
                return
            if not job:
                time.sleep(2)


if __name__ == "__main__":
    main()
