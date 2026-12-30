import hashlib
import json

from rdkit import Chem

from app import jobs


def _execute_md(run: dict) -> dict:
    try:
        from ase_md_workflows import MDConfig, molecule_from_smiles, run_md
        from ase.io import read
    except ImportError as exc:
        raise RuntimeError(
            "ASE-MD workflows are unavailable. Install the 'md' optional dependency "
            "or the docking worker environment."
        ) from exc

    workdir = jobs.data_dir() / "md-runs" / run["id"]
    workdir.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    config_values = json.loads(run["config"])
    config = MDConfig(
        steps=config_values["steps"],
        timestep_fs=config_values["timestep_fs"],
        temperature_k=config_values["temperature_k"],
        friction_per_fs=config_values["friction_per_fs"],
        sample_interval=config_values["sample_interval"],
        seed=config_values["seed"],
    )
    molecule = molecule_from_smiles(run["smiles"], seed=config.seed)
    md_result = run_md(molecule, workdir, config)
    frames = read(str(md_result.trajectory), ":")
    trajectory_mol = Chem.Mol(molecule)
    trajectory_blocks = []
    for frame_index, frame in enumerate(frames):
        mol = Chem.Mol(trajectory_mol)
        conformer = mol.GetConformer()
        for atom_index, position in enumerate(frame.positions):
            conformer.SetAtomPosition(atom_index, position)
        mol.SetProp("_Name", f"{run['name']} frame {frame_index}")
        block = Chem.MolToMolBlock(mol)
        trajectory_blocks.append(
            block + "\n>  <FRAME>\n"
            f"{frame_index}\n\n>  <TIME_FS>\n"
            f"{frame_index * config.sample_interval * config.timestep_fs}\n\n$$$$\n"
        )
    trajectory_sdf = "".join(trajectory_blocks)
    final_sdf = md_result.final_sdf.read_text(encoding="utf-8")
    energies_csv = md_result.energies.read_text(encoding="utf-8")
    metadata = md_result.metadata.read_text(encoding="utf-8")
    return {
        "name": run["name"],
        "smiles": run["smiles"],
        "workflow": "isolated-molecule Langevin MD",
        "limitations": [
            "Vacuum, isolated-molecule MMFF94 dynamics only.",
            "No solvent, protein, periodic boundaries, or binding free energy.",
            "A completed trajectory is not experimentally validated.",
        ],
        "settings": json.loads(metadata)["config"],
        "versions": json.loads(metadata),
        "trajectory_sdf": trajectory_sdf,
        "final_sdf": final_sdf,
        "energies_csv": energies_csv,
        "trajectory_frames": len(frames),
        "output_sha256": {
            "trajectory_sdf": hashlib.sha256(trajectory_sdf.encode("utf-8")).hexdigest(),
            "final_sdf": hashlib.sha256(final_sdf.encode("utf-8")).hexdigest(),
            "energies_csv": hashlib.sha256(energies_csv.encode("utf-8")).hexdigest(),
        },
    }


def execute_md(run: dict) -> dict:
    from app import worker

    return worker.execute_md(run)
