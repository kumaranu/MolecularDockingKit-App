import hashlib
import math
import re

from rdkit import Chem, rdBase
from rdkit.Chem import AllChem

from app import jobs, targets


def _execute_docking(job: dict) -> dict:
    from app import worker

    workdir = jobs.data_dir() / "jobs" / job["id"]
    workdir.mkdir(mode=0o700, parents=True, exist_ok=False)
    worker.use_batch_reference(job, workdir)
    mol = Chem.MolFromSmiles(job["smiles"])
    if mol is None:
        raise ValueError("Invalid SMILES.")
    conformer_seed = job.get("conformer_seed", 42)
    docking_seed = job.get("docking_seed")
    if not isinstance(conformer_seed, int):
        raise ValueError("Conformer seed must be an integer.")
    if docking_seed is not None and not isinstance(docking_seed, int):
        raise ValueError("Docking seed must be an integer.")
    mol = Chem.AddHs(mol)
    if AllChem.EmbedMolecule(mol, randomSeed=conformer_seed) != 0:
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

    worker.run_tool(["rbcavity", "-r", "system.prm", "-W"], workdir, "cavity.log")
    worker.run_tool(worker.rbdock_command(docking_seed), workdir, "docking.log")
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
    references = [ref for ref in Chem.SDMolSupplier(str(workdir / "reference.sd")) if ref is not None]
    if len(references) != 1:
        raise RuntimeError("Reference ligand did not contain exactly one valid molecule.")
    rmsd = worker.redocking_rmsd(poses[0], references[0])
    target_id = job.get("target_id") or targets.DEFAULT_TARGET
    target = targets.get_target(target_id)
    if target is None:
        raise ValueError("Unknown docking target.")
    custom = jobs.get_custom_target(target_id) if target.get("kind") == "custom" else None
    if target.get("kind") == "custom" and custom is None:
        raise ValueError("Custom docking target is unavailable.")
    result = {
        "name": job["name"],
        "smiles": job["smiles"],
        "score": score,
        "pose_sdf": pose_path.read_text(encoding="utf-8"),
        "target": "3SXR chain A" if target_id == targets.DEFAULT_TARGET else (
            target["name"] if custom is not None else f"{target['name']} ({target['pdb']})"
        ),
        "target_id": target_id,
        "reference_ligand": "1N1, chain A; used to define the cavity" if target_id == targets.DEFAULT_TARGET
        else "RCSB 3EML ZMA chain A residue 401; used to define the cavity" if target_id == "aa2ar"
        else "User-provided reference ligand; used to define the cavity" if custom is not None
        else "DUD-E crystal ligand; used to define the cavity",
        "settings": {
            "docking_runs": 1,
            "conformer_seed": conformer_seed,
            "docking_seed": int(seed.group(1)) if seed else "not recorded",
            "receptor_preparation": (
                "PDBFixer hydrogens at pH 7.4"
                if target_id in {targets.DEFAULT_TARGET, "aa2ar"}
                else "PDBFixer hydrogens at pH 7.4" if custom is not None and custom["preparation"] == "automatic"
                else "User-prepared MOL2 receptor" if custom is not None
                else "DUD-E receptor normalized with OpenMM; Open Babel hydrogens"
            ),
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
    warnings = [
        f"{name}: {warning}"
        for name in ("receptor.log", "reference.log", "cavity.log", "docking.log")
        if (workdir / name).is_file()
        for warning in worker.tool_warnings((workdir / name).read_text(encoding="utf-8"))
    ]
    if len(Chem.GetMolFrags(mol)) > 1:
        warnings.append("Input contains disconnected fragments; their relative geometry and docking score may be misleading.")
    if warnings:
        result["warnings"] = warnings
        result["limitations"].append("Inspect the reported warnings before interpreting this result.")
    if target_id in {targets.DEFAULT_TARGET, "aa2ar"} or (custom is not None and custom["preparation"] == "automatic"):
        result["settings"]["receptor_protonation_pH"] = 7.4
    if custom is not None:
        receptor_name = f"source-receptor.{custom['receptor_format']}"
        ligand_name = f"source-ligand.{custom['ligand_format']}"
        result["input_sha256"][receptor_name.replace(".", "_")] = hashlib.sha256((workdir / receptor_name).read_bytes()).hexdigest()
        result["input_sha256"][ligand_name.replace(".", "_")] = hashlib.sha256((workdir / ligand_name).read_bytes()).hexdigest()
        result["input_sha256"]["uploaded_receptor"] = hashlib.sha256(custom["receptor"].encode("utf-8")).hexdigest()
        result["settings"]["receptor_chain"] = custom["chain"] or "all supplied chains"
        result["limitations"].append("User-provided receptor and reference ligand require scientific review and must share a coordinate frame.")
    elif target_id != targets.DEFAULT_TARGET:
        result["input_sha256"]["source_receptor_pdb"] = hashlib.sha256((workdir / "source-receptor.pdb").read_bytes()).hexdigest()
        ligand_name = "source-ligand.sdf" if target_id == "aa2ar" else "source-ligand.mol2"
        result["input_sha256"][ligand_name.replace(".", "_")] = hashlib.sha256((workdir / ligand_name).read_bytes()).hexdigest()
        result["limitations"].append("DUD-E target preparation and cofactors require target-specific scientific review.")
    if rmsd is not None:
        result["redocking"] = {
            "heavy_atom_rmsd_angstrom": rmsd,
            "method": "symmetry-aware RDKit CalcRMS in the receptor coordinate frame; no alignment",
            "limitations": "The reference ligand also defined the cavity; this is not a blind test.",
        }
    return result


def execute_docking(job: dict) -> dict:
    from app import worker

    return worker.execute(job)
