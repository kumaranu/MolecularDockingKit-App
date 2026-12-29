"""Single-machine worker for unvalidated exploratory docking."""

from __future__ import annotations

import argparse
from collections import Counter
import fcntl
import hashlib
import json
import logging
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import resource
import traceback
from pathlib import Path

from rdkit import Chem, rdBase
from rdkit.Chem import AllChem, rdMolAlign
from ase.calculators.calculator import Calculator

from app import fep, jobs, targets
from app.adapters.sqlite_mep_repository import SQLiteMEPRepository
from app.adapters.sqlite_calculator_repository import SQLiteCalculatorRepository
from app.adapters.mep_executor import ASEMEPExecutor
from app.adapters.calculator_executor import ASECalculatorExecutor
from app.adapters.sqlite_md_repository import SQLiteMDRepository
from app.adapters.md_executor import ASEMDExecutor
from app.adapters.sqlite_docking_repository import SQLiteDockingRepository
from app.adapters.docking_executor import RDockDockingExecutor
from app.adapters.sqlite_fep_repository import SQLiteFEPRepository
from app.adapters.fep_executor import OpenFEFEPExecutor

mep_repository = SQLiteMEPRepository()
calculator_repository = SQLiteCalculatorRepository()
md_repository = SQLiteMDRepository()
docking_repository = SQLiteDockingRepository()
fep_repository = SQLiteFEPRepository()
mep_executor = ASEMEPExecutor()
calculator_executor = ASECalculatorExecutor()
md_executor = ASEMDExecutor()
docking_executor = RDockDockingExecutor()
fep_executor = OpenFEFEPExecutor()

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


def tool_warnings(output: str) -> list[str]:
    lines = output.replace("\x00", "").splitlines()
    warnings = []
    for index, line in enumerate(lines):
        if "warning" in line.lower():
            detail = line.strip()
            if "RBT_MODEL_ERROR" in line and index + 1 < len(lines):
                detail += f": {lines[index + 1].strip()}"
            warnings.append(detail[:300])
    return warnings


def run_tool(command: list[str], workdir: Path, log_name: str) -> None:
    completed = subprocess.run(
        command, cwd=workdir, capture_output=True, text=True, check=False
    )
    output = completed.stdout + "\n" + completed.stderr
    (workdir / log_name).write_text(output, encoding="utf-8")
    warnings = tool_warnings(output)
    if completed.returncode:
        detail = next((line.strip() for line in output.splitlines() if line.strip()), "No diagnostic output.")
        raise RuntimeError(f"{command[0]} failed (exit {completed.returncode}): {detail[:300]}. See {log_name}.")
    unsupported = next((warning for warning in warnings if "undefined tripos type" in warning.lower()), None)
    if unsupported:
        raise RuntimeError(f"rDock does not recognize an atom type: {unsupported}. See {log_name}.")


def prepare_reference(workdir: Path) -> None:
    try:
        from openmm.app import PDBFile
        from pdbfixer import PDBFixer
    except ImportError as exc:
        raise RuntimeError("OpenMM/PDBFixer is unavailable for receptor preparation.") from exc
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


def prepare_benchmark_reference(target_id: str, workdir: Path) -> None:
    try:
        from openmm.app import PDBFile
        from pdbfixer import PDBFixer
    except ImportError as exc:
        raise RuntimeError("OpenMM/PDBFixer is unavailable for receptor preparation.") from exc
    receptor = targets.benchmark_input(target_id, "receptor.pdb")
    ligand_name = "reference.sdf" if target_id == "aa2ar" else "crystal_ligand.mol2"
    ligand = targets.benchmark_input(target_id, ligand_name)
    ligand_copy = "source-ligand.sdf" if target_id == "aa2ar" else "source-ligand.mol2"
    shutil.copyfile(receptor, workdir / "source-receptor.pdb")
    shutil.copyfile(ligand, workdir / ligand_copy)
    pdb = PDBFile(str(receptor))
    atoms = list(pdb.topology.atoms())
    if not atoms:
        raise RuntimeError("The benchmark receptor contains unknown elements.")
    expected: Counter[str] = Counter()
    for atom in atoms:
        if atom.element is None:
            raise RuntimeError("The benchmark receptor contains unknown elements.")
        if atom.element.symbol != "H":
            expected[atom.element.symbol] += 1
    if expected["Zn"]:
        raise RuntimeError(
            "This receptor contains zinc; the current rDock setup does not recognize "
            "its atom type or model metal coordination. Target-specific preparation is required."
        )
    if target_id == "aa2ar":
        fixer = PDBFixer(filename=str(receptor))
        fixer.findMissingResidues()
        fixer.findNonstandardResidues()
        fixer.findMissingAtoms()
        if fixer.missingResidues or fixer.nonstandardResidues or fixer.missingAtoms:
            raise RuntimeError("Receptor requires manual preparation before protonation.")
        fixer.addMissingHydrogens(7.4)
        topology, positions = fixer.topology, fixer.positions
    else:
        topology, positions = pdb.topology, pdb.positions
    with (workdir / "normalized-receptor.pdb").open("w", encoding="utf-8") as file:
        PDBFile.writeFile(topology, positions, file, keepIds=True)
    command = ["obabel", "normalized-receptor.pdb", "-O", "receptor.mol2"]
    if target_id != "aa2ar":
        command.append("-h")
    run_tool(command, workdir, "receptor.log")
    converted = Chem.MolFromMol2File(str(workdir / "receptor.mol2"), sanitize=False, removeHs=False)
    if converted is None:
        raise RuntimeError("The converted receptor could not be read.")
    actual = Counter(atom.GetSymbol() for atom in converted.GetAtoms() if atom.GetSymbol() != "H")
    if expected != actual:
        raise RuntimeError("Receptor conversion changed the heavy-atom composition.")
    if any(atom.GetSymbol() == "H" and atom.GetDegree() != 1 for atom in converted.GetAtoms()):
        raise RuntimeError("Receptor conversion produced disconnected hydrogens.")
    run_tool(["obabel", ligand_copy, "-O", "reference.sd", "-h"], workdir, "reference.log")
    references = [ref for ref in Chem.SDMolSupplier(str(workdir / "reference.sd")) if ref is not None]
    if len(references) != 1:
        raise RuntimeError("Reference ligand did not contain exactly one valid molecule.")
    (workdir / "system.prm").write_text(SYSTEM.replace("3SXR_EXPERIMENTAL", f"{target_id.upper()}_EXPERIMENTAL"), encoding="utf-8")


def prepare_custom_reference(target: dict, workdir: Path) -> None:
    try:
        from openmm.app import PDBFile
        from pdbfixer import PDBFixer
    except ImportError as exc:
        raise RuntimeError("OpenMM/PDBFixer is unavailable for receptor preparation.") from exc
    receptor_format = target["receptor_format"]
    ligand_format = target["ligand_format"]
    source = workdir / f"source-receptor.{receptor_format}"
    ligand = workdir / f"source-ligand.{ligand_format}"
    receptor = target["receptor"]
    if target["preparation"] == "automatic":
        if target["chain"]:
            lines = [
                line for line in receptor.splitlines()
                if line.startswith(("ATOM  ", "HETATM")) and line[21:22] == target["chain"]
            ]
            if not lines:
                raise ValueError("The selected receptor chain contains no atoms.")
            receptor = "\n".join(lines) + "\nEND\n"
        source.write_text(receptor, encoding="utf-8")
        fixer = PDBFixer(filename=str(source))
        fixer.findMissingResidues()
        fixer.findNonstandardResidues()
        fixer.findMissingAtoms()
        if fixer.missingResidues or fixer.nonstandardResidues or fixer.missingAtoms:
            raise RuntimeError("Receptor requires manual preparation before protonation.")
        fixer.addMissingHydrogens(7.4)
        with (workdir / "receptor_fixed.pdb").open("w", encoding="utf-8") as file:
            PDBFile.writeFile(fixer.topology, fixer.positions, file, keepIds=True)
        run_tool(["obabel", "receptor_fixed.pdb", "-O", "receptor.mol2"], workdir, "receptor.log")
    else:
        source.write_text(receptor, encoding="utf-8")
        shutil.copyfile(source, workdir / "receptor.mol2")
    ligand.write_text(target["ligand"], encoding="utf-8")
    run_tool(["obabel", ligand.name, "-O", "reference.sd", "-h"], workdir, "reference.log")
    references = [ref for ref in Chem.SDMolSupplier(str(workdir / "reference.sd")) if ref is not None]
    if len(references) != 1:
        raise RuntimeError("Reference ligand did not contain exactly one valid molecule.")
    (workdir / "system.prm").write_text(
        SYSTEM.replace("3SXR_EXPERIMENTAL", "CUSTOM_EXPERIMENTAL"), encoding="utf-8"
    )


def use_batch_reference(job: dict, workdir: Path) -> None:
    target_id = job.get("target_id") or targets.DEFAULT_TARGET
    target = targets.get_target(target_id)
    if target is None:
        raise ValueError("Unknown docking target.")
    custom = jobs.get_custom_target(target_id) if target.get("kind") == "custom" else None
    if target.get("kind") == "custom" and custom is None:
        raise ValueError("Custom docking target is unavailable.")
    batch_id = job.get("batch_id")
    if batch_id is None:
        if target_id == targets.DEFAULT_TARGET:
            prepare_reference(workdir)
        elif custom is not None:
            prepare_custom_reference(custom, workdir)
        else:
            prepare_benchmark_reference(target_id, workdir)
        return
    if not re.fullmatch(r"[0-9a-f]{32}", batch_id):
        raise ValueError("Invalid batch identifier.")
    batchdir = jobs.data_dir() / "batches" / batch_id
    files = ["receptor.mol2", "reference.sd", "system.prm"]
    if custom is not None:
        files.extend([f"source-receptor.{custom['receptor_format']}", f"source-ligand.{custom['ligand_format']}"])
    elif target_id != targets.DEFAULT_TARGET:
        files.extend(["source-receptor.pdb", "source-ligand.sdf" if target_id == "aa2ar" else "source-ligand.mol2"])
    if (batchdir / "ready").is_file():
        logs = [name for name in ("receptor.log", "reference.log") if (batchdir / name).is_file()]
        for name in [*files, *logs]:
            shutil.copyfile(batchdir / name, workdir / name)
        return
    if target_id == targets.DEFAULT_TARGET:
        prepare_reference(workdir)
    elif custom is not None:
        prepare_custom_reference(custom, workdir)
    else:
        prepare_benchmark_reference(target_id, workdir)
    batchdir.mkdir(mode=0o700, parents=True, exist_ok=True)
    logs = [name for name in ("receptor.log", "reference.log") if (workdir / name).is_file()]
    for name in [*files, *logs]:
        shutil.copyfile(workdir / name, batchdir / name)
    (batchdir / "ready").write_text("prepared\n", encoding="utf-8")


def redocking_rmsd(pose: Chem.Mol, reference: Chem.Mol) -> float | None:
    pose = Chem.RemoveHs(pose)
    reference = Chem.RemoveHs(reference)
    if Chem.MolToSmiles(pose) != Chem.MolToSmiles(reference):
        return None
    return float(rdMolAlign.CalcRMS(pose, reference))


def rbdock_command(docking_seed: int | None) -> list[str]:
    command = [
        "rbdock", "-i", "input.sd", "-o", "pose", "-r", "system.prm",
        "-p", "dock.prm", "-n", "1",
    ]
    if docking_seed is not None:
        command.extend(["-s", str(docking_seed)])
    return command


def mep_analysis(result: dict, metadata: dict) -> dict:
    lines = result.energies.read_text(encoding="utf-8").strip().splitlines()
    rows = []
    if len(lines) > 1:
        headers = lines[0].split(",")
        for line in lines[1:]:
            values = line.split(",")
            rows.append(dict(zip(headers, values)))
    relative = [float(row["relative_to_reactant_eV"]) for row in rows if "relative_to_reactant_eV" in row]
    if not relative:
        relative = [0.0]
    highest_index = int(metadata["highest_image"])
    highest_relative = float(relative[highest_index]) if 0 <= highest_index < len(relative) else max(relative)
    product_relative = float(metadata["product_relative_energy_ev"])
    forward_barrier = max(0.0, highest_relative)
    reverse_barrier = max(0.0, highest_relative - product_relative)
    stage_rows = metadata.get("stages", [])
    highest_residual = max(
        (float(stage.get("residual_ev_per_a", 0.0)) for stage in stage_rows),
        default=0.0,
    )
    return {
        "reactant_relative_ev": 0.0,
        "product_relative_ev": product_relative,
        "highest_image_relative_ev": highest_relative,
        "forward_barrier_ev": forward_barrier,
        "reverse_barrier_ev": reverse_barrier,
        "barrier_asymmetry_ev": forward_barrier - reverse_barrier,
        "energy_range_ev": max(relative) - min(relative),
        "highest_stage_residual_ev_per_a": highest_residual,
        "image_count": len(relative),
    }


def mep_analysis_csv(analysis: dict) -> str:
    headers = [
        "metric",
        "value",
        "unit",
    ]
    units = {
        "reactant_relative_ev": "eV",
        "product_relative_ev": "eV",
        "highest_image_relative_ev": "eV",
        "forward_barrier_ev": "eV",
        "reverse_barrier_ev": "eV",
        "barrier_asymmetry_ev": "eV",
        "energy_range_ev": "eV",
        "highest_stage_residual_ev_per_a": "eV/Angstrom",
        "image_count": "images",
    }
    lines = [",".join(headers)]
    for key, value in analysis.items():
        lines.append(",".join([key, str(value), units.get(key, "")]))
    return "\n".join(lines) + "\n"


class NumericalForceCalculator(Calculator):
    implemented_properties = ["energy", "forces"]

    def __init__(self, run: dict, workdir: Path, displacement: float = 0.005):
        Calculator.__init__(self)
        self.run = run
        self.workdir = workdir
        self.displacement = displacement
        self.calculation_count = 0
        self.last_atoms = None
        try:
            from ase_calculator_workflows import (
                SinglePointConfig,
                read_geometry,
                run_single_point,
            )
            from dataclasses import fields
            import numpy as np
        except ImportError as exc:
            raise RuntimeError(
                "Numerical force NEB requires the ase-calculator-workflows package."
            ) from exc
        self.SinglePointConfig = SinglePointConfig
        self.read_geometry = read_geometry
        self.run_single_point = run_single_point
        self.allowed_fields = {field.name for field in fields(SinglePointConfig)}
        self.np = np

    def reset(self) -> None:
        pass

    def calculate(self, atoms=None, properties=None, system_changes=None) -> None:
        if atoms is None:
            atoms = self.last_atoms
        if atoms is None:
            raise RuntimeError("Numerical force calculator has no geometry.")
        self.last_atoms = atoms.copy()

        atoms_copy = atoms.copy()
        xyz = self.workdir / f"central-{self.calculation_count}.xyz"
        from ase.io import write
        write(str(xyz), atoms_copy, format="xyz")
        central = self._single_point(atoms_copy, f"central-{self.calculation_count}")
        forces = self.np.zeros((len(atoms_copy), 3), dtype=float)
        for atom_index in range(len(atoms_copy)):
            for coordinate in range(3):
                plus = atoms_copy.copy()
                minus = atoms_copy.copy()
                plus.positions[atom_index, coordinate] += self.displacement
                minus.positions[atom_index, coordinate] -= self.displacement
                plus_energy = self._single_point(plus, f"plus-{self.calculation_count}-{atom_index}-{coordinate}")
                minus_energy = self._single_point(minus, f"minus-{self.calculation_count}-{atom_index}-{coordinate}")
                forces[atom_index, coordinate] = -(plus_energy - minus_energy) / (2 * self.displacement)
        self.calculation_count += 1
        self.results = {
            "energy": central,
            "forces": forces,
        }

    def _single_point(self, atoms, label: str) -> float:
        config_values = self.run
        options = dict(config_values.get("calculator_options") or {})
        allowed_options = {
            key: value for key, value in options.items()
            if key in self.allowed_fields
        }
        engine = config_values["calculator"]
        model_b64 = config_values.get("model_b64")
        model_filename = config_values.get("model_filename")
        model_path = self.workdir / (model_filename or "trusted-model")
        if model_b64 and not model_path.exists():
            model_path.write_bytes(model_b64.encode("latin1"))

        model_options = {
            "mace_off": "mace_model_path",
            "mace_mp": "mace_model_path",
            "uma": "uma_model_path",
            "matgl": "matgl_model_dir",
            "mattersim": "mattersim_model_path",
            "orb": "orb_model_path",
            "nequip": "nequip_model_path",
            "deepmd": "deepmd_model_path",
            "aimnet2": "aimnet2_model_path",
            "aceff": "aceff_model_path",
            "mlip": "mlip_model_path",
            "lightaimd": "lightaimd_basis_path",
        }
        if model_b64 and engine in model_options:
            allowed_options[model_options[engine]] = str(model_path)

        config = self.SinglePointConfig(
            engine=engine,
            method=config_values.get("calculator_method", "PBE"),
            basis=config_values.get("calculator_basis", "none"),
            charge=config_values.get("calculator_charge", 0),
            multiplicity=config_values.get("calculator_multiplicity", 1),
            executable=config_values.get("calculator_executable", ""),
            nprocs=config_values.get("calculator_nprocs", 1),
            **allowed_options,
        )
        output = self.workdir / f"numerical-{label}-{self.calculation_count}"
        if not output.exists():
            result = self.run_single_point(atoms, str(output), config)
            return float(result.energy_ev)
        raise RuntimeError("Numerical force output path collision.")

def _execute_mep(run: dict) -> dict:
    try:
        from ase_ts_mep_workflows import NEBConfig, read_endpoint, run_neb
        from ase.calculators.emt import EMT
        from ase.io import read, write
    except ImportError as exc:
        raise RuntimeError(
            "ASE TS/MEP workflows are unavailable. Install the 'mep' optional dependency "
            "or the docking worker environment."
        ) from exc

    workdir = jobs.data_dir() / "mep-runs" / run["id"]
    workdir.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    workdir.mkdir(mode=0o700, parents=False, exist_ok=False)
    reactant_path = workdir / "reactant.xyz"
    product_path = workdir / "product.xyz"
    reactant_path.write_text(run["reactant_xyz"], encoding="utf-8")
    product_path.write_text(run["product_xyz"], encoding="utf-8")

    config_values = json.loads(run["config"])
    calculator_name = config_values["calculator"]
    calculator_metadata = {"calculator": calculator_name}
    if calculator_name == "mace":
        model_b64 = config_values.get("model_b64")
        try:
            from mace.calculators import MACECalculator
        except ImportError as exc:
            raise RuntimeError(
                "MACE is unavailable. Install the MACE dependencies in the worker environment."
            ) from exc
        model_path = workdir / "trusted.model"
        if model_b64:
            model_path.write_bytes(model_b64.encode("latin1"))
        else:
            model_path_env = os.environ.get("MDK_MACE_MODEL")
            default_model = Path(model_path_env) if model_path_env else jobs.ROOT / "models" / "MACE_model_cpu_double.model"
            default_model = default_model.resolve()
            if not default_model.is_file():
                raise RuntimeError(
                    "No MACE model override was uploaded and the server default MACE model is missing."
                )
            shutil.copyfile(default_model, model_path)
        calculator = MACECalculator(model_paths=[str(model_path)], device="cpu", default_dtype="float64")
        calculator_metadata.update({
            "model_sha256": hashlib.sha256(model_path.read_bytes()).hexdigest(),
            "model_filename": model_path.name,
        })
    elif calculator_name == "xtb":
        xtb_site = os.environ.get("MDK_XTB_PYTHON_SITE")
        if xtb_site:
            site_packages = str(Path(xtb_site).resolve())
            if site_packages not in sys.path:
                sys.path.insert(0, site_packages)
        try:
            from xtb.ase.calculator import XTB
        except ImportError as exc:
            raise RuntimeError(
                "xTB is unavailable. Install xtb-python and the xTB executable in the worker environment."
            ) from exc
        xtb_method = config_values.get("xtb_method", "GFN2-xTB")
        if xtb_method not in {"GFN0-xTB", "GFN1-xTB", "GFN2-xTB", "GFN-FF"}:
            raise RuntimeError("Unsupported xTB method.")
        if not shutil.which("xtb"):
            raise RuntimeError("The xTB executable was not found in the worker PATH.")
        calculator = XTB(method=xtb_method)
        calculator_metadata.update({
            "xtb_method": xtb_method,
            "xtb_executable": shutil.which("xtb"),
        })
    elif calculator_name in {
        "gaussian", "orca", "nwchem", "psi4", "pyscf", "cp2k", "vasp",
        "gpaw", "espresso", "dftb", "qchem", "lammps", "turbomole",
        "gamess_us", "abinit", "aims", "castep", "mopac", "openmolcas",
        "dalton", "cfour", "siesta", "adf", "terachem", "jaguar",
        "quantumatk", "mace_off", "torchani", "mace_mp", "chgnet",
        "openmm", "uma", "matgl", "mattersim", "matlantis", "orb",
        "nequip", "deepmd", "aimnet2", "aceff", "mlip", "lightaimd",
        "ferminet", "molpro", "gromacs", "amber",
    }:
        executable = config_values.get("calculator_executable", "")
        if not executable:
            raise RuntimeError(
                f"{calculator_name} needs an executable or Python interpreter for numerical-force NEB."
            )
        calculator = NumericalForceCalculator(config_values, workdir)
        calculator_metadata.update({
            "calculator": calculator_name,
            "force_method": "numerical-finite-difference",
            "displacement_angstrom": 0.005,
            "executable": executable,
        })
    else:
        calculator = EMT()

    reactant = read_endpoint(reactant_path)
    product = read_endpoint(product_path)
    result = run_neb(
        reactant,
        product,
        calculator,
        workdir / "neb-output",
        NEBConfig(
            images=config_values["images"],
            fmax=config_values["fmax"],
            steps=config_values["steps"],
            spring=config_values["spring"],
            interpolation=config_values["interpolation"],
            climb=config_values["climb"],
        ),
        calculator_metadata=calculator_metadata,
    )
    metadata = json.loads(result.metadata.read_text(encoding="utf-8"))
    snapshots = read(str(result.path), ":")
    path_xyz = ""
    for snapshot in snapshots:
        xyz_io = workdir / "frame.xyz"
        write(str(xyz_io), snapshot, format="xyz")
        path_xyz += xyz_io.read_text(encoding="utf-8")
    (workdir / "neb-output" / "path.xyz").write_text(path_xyz, encoding="utf-8")
    neb_log = (workdir / "neb-output" / "neb.log").read_text(encoding="utf-8")
    climb_log_path = workdir / "neb-output" / "climb.log"
    climb_log = climb_log_path.read_text(encoding="utf-8") if climb_log_path.is_file() else None
    analysis = mep_analysis(result, metadata)
    analysis_csv = mep_analysis_csv(analysis)
    return {
        "name": run["name"],
        "workflow": "ASE NEB/CI-NEB minimum-energy path",
        "converged": result.converged,
        "stages": metadata["stages"],
        "highest_image": metadata["highest_image"],
        "maximum_relative_energy_ev": metadata["maximum_relative_energy_ev"],
        "product_relative_energy_ev": metadata["product_relative_energy_ev"],
        "limitations": [
            "Isolated-system NEB/CI-NEB only.",
            "No endpoint optimization, frequency verification, IRC, solvent, periodic treatment, or FEP.",
            "A converged highest image is not automatically a validated transition state or free-energy barrier.",
        ] + (
            ["Numerical catalog engines use finite-difference forces and are substantially slower than direct-force engines."]
            if calculator_name not in {"emt", "mace", "xtb"} else []
        ),
        "settings": metadata["config"],
        "calculator": metadata["calculator"],
        "versions": {
            "ase": metadata["ase_version"],
            "numpy": metadata["numpy_version"],
        },
        "path_xyz": path_xyz,
        "energies_csv": result.energies.read_text(encoding="utf-8"),
        "analysis": analysis,
        "analysis_csv": analysis_csv,
        "neb_log": neb_log,
        "climb_log": climb_log,
        "metadata": metadata,
        "path_frames": len(snapshots),
        "output_sha256": {
            "path_xyz": hashlib.sha256(path_xyz.encode("utf-8")).hexdigest(),
            "energies_csv": hashlib.sha256(result.energies.read_bytes()).hexdigest(),
            "metadata": hashlib.sha256(result.metadata.read_bytes()).hexdigest(),
        },
    }


def _execute_calculator(run: dict) -> dict:
    try:
        from ase_calculator_workflows import (
            SinglePointConfig,
            read_geometry,
            run_single_point,
        )
        from dataclasses import fields
    except ImportError as exc:
        raise RuntimeError(
            "ASE calculator workflows are unavailable. Install the 'calculators' optional dependency "
            "or the docking worker environment."
        ) from exc

    workdir = jobs.data_dir() / "calculator-runs" / run["id"]
    workdir.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    workdir.mkdir(mode=0o700, parents=False, exist_ok=False)
    geometry = workdir / "geometry.xyz"
    geometry.write_text(run["geometry_xyz"], encoding="utf-8")

    config_values = json.loads(run["config"])
    model_b64 = config_values.get("model_b64")
    model_path = workdir / (config_values.get("model_filename") or "trusted-model")
    if model_b64:
        model_path.write_bytes(model_b64.encode("latin1"))

    options = config_values.get("options") or {}
    allowed = {field.name for field in fields(SinglePointConfig)}
    filtered_options = {key: value for key, value in options.items() if key in allowed}

    engine = config_values["engine"]
    model_options = {
        "mace_off": "mace_model_path",
        "mace_mp": "mace_model_path",
        "uma": "uma_model_path",
        "matgl": "matgl_model_dir",
        "mattersim": "mattersim_model_path",
        "orb": "orb_model_path",
        "nequip": "nequip_model_path",
        "deepmd": "deepmd_model_path",
        "aimnet2": "aimnet2_model_path",
        "aceff": "aceff_model_path",
        "mlip": "mlip_model_path",
        "lightaimd": "lightaimd_basis_path",
    }
    if model_b64 and engine in model_options:
        filtered_options[model_options[engine]] = str(model_path)

    config = SinglePointConfig(
        engine=engine,
        method=config_values["method"],
        basis=config_values["basis"],
        charge=config_values["charge"],
        multiplicity=config_values["multiplicity"],
        executable=config_values["executable"],
        nprocs=config_values["nprocs"],
        **filtered_options,
    )
    atoms = read_geometry(str(geometry))
    output_dir = workdir / "output"
    result = run_single_point(atoms, str(output_dir), config)
    metadata_path = Path(result.metadata)
    result_metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    return {
        "name": run["name"],
        "workflow": "ASE single-point calculator",
        "engine": engine,
        "method": config_values["method"],
        "basis": config_values["basis"],
        "charge": config_values["charge"],
        "multiplicity": config_values["multiplicity"],
        "energy_ev": result.energy_ev,
        "metadata": result_metadata,
        "limitations": [
            "Single-point energy only.",
            "No forces, stress, geometry optimization, NEB, or transition-state verification.",
            "External engine availability, convergence, licensing, and numerical settings require validation.",
        ],
        "output_sha256": {
            "geometry_xyz": hashlib.sha256(run["geometry_xyz"].encode("utf-8")).hexdigest(),
            "metadata": hashlib.sha256(metadata_path.read_bytes()).hexdigest(),
        },
    }


def execute_calculator(run: dict) -> dict:
    workdir = jobs.data_dir() / "calculator-runs" / run["id"]
    workdir.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        return _execute_calculator(run)
    except BaseException as exc:
        workdir.mkdir(mode=0o700, parents=True, exist_ok=True)
        log = workdir / "error.log"
        log.write_text(
            f"{type(exc).__name__}: {str(exc) or type(exc).__name__}\n\n"
            f"{traceback.format_exc()}",
            encoding="utf-8",
        )
        raise


def execute_mep(run: dict) -> dict:
    workdir = jobs.data_dir() / "mep-runs" / run["id"]
    workdir.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        return _execute_mep(run)
    except BaseException as exc:
        workdir.mkdir(mode=0o700, parents=True, exist_ok=True)
        log = workdir / "error.log"
        log.write_text(
            f"{type(exc).__name__}: {str(exc) or type(exc).__name__}\n\n"
            f"{traceback.format_exc()}",
            encoding="utf-8",
        )
        raise


def execute_md(run: dict) -> dict:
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


def execute(job: dict) -> dict:
    workdir = jobs.data_dir() / "jobs" / job["id"]
    workdir.mkdir(mode=0o700, parents=True, exist_ok=False)
    use_batch_reference(job, workdir)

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

    run_tool(["rbcavity", "-r", "system.prm", "-W"], workdir, "cavity.log")
    docking_command = rbdock_command(docking_seed)
    run_tool(docking_command, workdir, "docking.log")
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
    rmsd = redocking_rmsd(poses[0], references[0])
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
        for warning in tool_warnings((workdir / name).read_text(encoding="utf-8"))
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


def positive_resource_limit(name: str) -> int | None:
    value = os.environ.get(name)
    if value is None:
        return None
    if not value.isascii() or not value.isdecimal() or int(value) < 1:
        raise RuntimeError(f"{name} must be a positive integer.")
    return int(value)


def apply_job_resource_limits() -> None:
    cpu_seconds = positive_resource_limit("MDK_JOB_CPU_SECONDS")
    address_mb = positive_resource_limit("MDK_JOB_MAX_RSS_MB")
    output_mb = positive_resource_limit("MDK_JOB_MAX_OUTPUT_MB")
    if cpu_seconds is not None:
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds))
    if address_mb is not None:
        address_bytes = address_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (address_bytes, address_bytes))
    if output_mb is not None:
        output_bytes = output_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_FSIZE, (output_bytes, output_bytes))


def execute_mep_with_timeout(run: dict, workspace: str, timeout: float) -> dict:
    started_at = time.monotonic()
    with tempfile.TemporaryFile(mode="w+t", encoding="utf-8", dir=jobs.data_dir()) as result_file:
        process = subprocess.Popen(
            [sys.executable, "-m", "app.worker", "--execute-job", str(result_file.fileno())],
            stdin=subprocess.PIPE,
            text=True,
            pass_fds=(result_file.fileno(),),
            start_new_session=True,
            preexec_fn=apply_job_resource_limits,
        )
        try:
            process.communicate(
                json.dumps({"mep_run": run, "workspace": workspace}),
                timeout=timeout,
            )
        except BaseException:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
            raise
        result_file.seek(0)
        response = json.load(result_file)
        if process.returncode != 0:
            detail = response.get("error", f"MEP subprocess failed (exit {process.returncode}).")
            tb = response.get("traceback")
            if tb:
                detail = f"{detail}\n\nSubprocess traceback:\n{tb}"
            raise RuntimeError(detail)
        if not isinstance(response.get("result"), dict):
            raise RuntimeError("MEP subprocess returned an invalid result.")
        result = response["result"]
        result["resource_usage"] = {
            "elapsed_seconds": round(time.monotonic() - started_at, 3),
            "timeout_seconds": timeout,
        }
        return result


def execute_fep_with_timeout(task: dict, workspace: str, timeout: float) -> dict:
    started_at = time.monotonic()
    with tempfile.TemporaryFile(mode="w+t", encoding="utf-8", dir=jobs.data_dir()) as result_file:
        process = subprocess.Popen(
            [sys.executable, "-m", "app.worker", "--execute-job", str(result_file.fileno())],
            stdin=subprocess.PIPE, text=True, pass_fds=(result_file.fileno(),),
            start_new_session=True, preexec_fn=apply_job_resource_limits,
        )
        try:
            process.communicate(json.dumps({"fep_task": task, "workspace": workspace}), timeout=timeout)
        except BaseException:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
            raise
        result_file.seek(0)
        try:
            response = json.load(result_file)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"FEP subprocess did not return a result (exit {process.returncode}).") from exc
        if process.returncode:
            raise RuntimeError(response.get("error", f"FEP subprocess failed (exit {process.returncode})."))
        if not isinstance(response.get("result"), dict):
            raise RuntimeError("FEP subprocess returned an invalid result.")
        result = response["result"]
        result["resource_usage"] = {
            "elapsed_seconds": round(time.monotonic() - started_at, 3),
            "timeout_seconds": timeout,
        }
        return result


def execute_md_with_timeout(run: dict, workspace: str, timeout: float) -> dict:
    started_at = time.monotonic()
    with tempfile.TemporaryFile(mode="w+t", encoding="utf-8", dir=jobs.data_dir()) as result_file:
        process = subprocess.Popen(
            [sys.executable, "-m", "app.worker", "--execute-job", str(result_file.fileno())],
            stdin=subprocess.PIPE,
            text=True,
            pass_fds=(result_file.fileno(),),
            start_new_session=True,
            preexec_fn=apply_job_resource_limits,
        )
        try:
            process.communicate(
                json.dumps({"md_run": run, "workspace": workspace}),
                timeout=timeout,
            )
        except BaseException:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
            raise
        result_file.seek(0)
        response = json.load(result_file)
        if process.returncode != 0:
            raise RuntimeError(response.get("error", f"MD subprocess failed (exit {process.returncode})."))
        if not isinstance(response.get("result"), dict):
            raise RuntimeError("MD subprocess returned an invalid result.")
        result = response["result"]
        result["resource_usage"] = {
            "elapsed_seconds": round(time.monotonic() - started_at, 3),
            "timeout_seconds": timeout,
        }
        return result


def execute_with_timeout(job: dict, workspace: str, timeout: float) -> dict:
    started_at = time.monotonic()
    with tempfile.TemporaryFile(mode="w+t", encoding="utf-8", dir=jobs.data_dir()) as result_file:
        process = subprocess.Popen(
            [sys.executable, "-m", "app.worker", "--execute-job", str(result_file.fileno())],
            stdin=subprocess.PIPE, text=True, pass_fds=(result_file.fileno(),),
            start_new_session=True,
            preexec_fn=apply_job_resource_limits,
        )
        try:
            process.communicate(json.dumps({"job": job, "workspace": workspace}), timeout=timeout)
        except BaseException:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
            raise
        result_file.seek(0)
        try:
            response = json.load(result_file)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"Docking subprocess exited without a valid result (exit {process.returncode}).") from exc
        if not isinstance(response, dict):
            raise RuntimeError("Docking subprocess returned an invalid result.")
        if process.returncode != 0:
            raise RuntimeError(response.get("error", f"Docking subprocess failed (exit {process.returncode})."))
        if not isinstance(response.get("result"), dict):
            raise RuntimeError("Docking subprocess returned an invalid result.")
        result = response["result"]
        result["resource_usage"] = {
            "elapsed_seconds": round(time.monotonic() - started_at, 3),
            "timeout_seconds": timeout,
            "cpu_seconds_limit": positive_resource_limit("MDK_JOB_CPU_SECONDS"),
            "address_space_mb_limit": positive_resource_limit("MDK_JOB_MAX_RSS_MB"),
            "output_mb_limit": positive_resource_limit("MDK_JOB_MAX_OUTPUT_MB"),
        }
        return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="Process at most one queued job.")
    parser.add_argument("--execute-job", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.execute_job is not None:
        with os.fdopen(args.execute_job, "w", encoding="utf-8") as result_file:
            try:
                payload = json.load(sys.stdin)
                with jobs.account_workspace(payload["workspace"]):
                    if "fep_task" in payload:
                        result = fep_executor.execute(payload["fep_task"])
                    elif "calculator_run" in payload:
                        result = calculator_executor.execute(payload["calculator_run"])
                    elif "mep_run" in payload:
                        result = mep_executor.execute(payload["mep_run"])
                    elif "md_run" in payload:
                        result = md_executor.execute(payload["md_run"])
                    else:
                        result = docking_executor.execute(payload["job"])
                json.dump({"result": result}, result_file)
            except Exception as exc:
                logger.exception("Docking subprocess failed")
                json.dump(
                    {
                        "error": str(exc) or type(exc).__name__,
                        "traceback": traceback.format_exc(),
                    },
                    result_file,
                )
                raise SystemExit(1) from exc
        return
    timeout_value = os.environ.get("MDK_JOB_TIMEOUT_SECONDS")
    if timeout_value is not None and (not timeout_value.isascii() or not timeout_value.isdecimal() or int(timeout_value) < 1):
        parser.error("MDK_JOB_TIMEOUT_SECONDS must be a positive integer.")
    job_timeout = int(timeout_value) if timeout_value is not None else None
    if os.environ.get("MDK_ENABLE_FEP") == "1" and job_timeout is None:
        parser.error("MDK_JOB_TIMEOUT_SECONDS is required when MDK_ENABLE_FEP=1.")
    for limit_name in ("MDK_JOB_CPU_SECONDS", "MDK_JOB_MAX_RSS_MB", "MDK_JOB_MAX_OUTPUT_MB"):
        limit_value = os.environ.get(limit_name)
        if limit_value is not None and (
            not limit_value.isascii()
            or not limit_value.isdecimal()
            or int(limit_value) < 1
        ):
            parser.error(f"{limit_name} must be a positive integer.")
    for binary in ("obabel", "rbcavity", "rbdock"):
        if not shutil.which(binary):
            parser.error(f"{binary} not found on PATH; activate the docking environment.")
    root = os.environ.get("RBT_ROOT")
    if not root or not (Path(root) / "data" / "RbtElements.dat").is_file():
        parser.error("RBT_ROOT is not configured; activate the docking environment.")
    os.environ.setdefault("OPENMM_CPU_THREADS", "1")
    account_mode = os.environ.get("MDK_LOCAL_ACCOUNT") == "1"
    data_root = jobs.account_data_dir() if account_mode else jobs.data_dir()
    data_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (data_root / "worker.lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error("A local worker is already running for this data directory.")
        initialized: set[str] = set()
        waiting = False
        ready = False
        cursor = 0
        while True:
            workspaces = jobs.account_workspaces() if account_mode else ["owner"]
            if not workspaces:
                if not waiting:
                    print("Waiting for the first account to claim the workspace.", flush=True)
                    waiting = True
                if args.once:
                    return
                time.sleep(2)
                continue
            for workspace in workspaces:
                if workspace not in initialized:
                    with jobs.account_workspace(workspace):
                        docking_repository.fail_interrupted()
                        md_repository.fail_interrupted()
                        mep_repository.fail_interrupted()
                        fep_repository.fail_interrupted()
                        calculator_repository.fail_interrupted()
                    initialized.add(workspace)
            if not ready:
                print("Local docking worker ready.", flush=True)
                ready = True
            job = None
            md_run = None
            mep_run = None
            calculator_run = None
            for offset in range(len(workspaces)):
                index = (cursor + offset) % len(workspaces)
                with jobs.account_workspace(workspaces[index]):
                    job = docking_repository.claim()
                    if job:
                        cursor = (index + 1) % len(workspaces)
                        print(f"Running job {job['id']}.", flush=True)
                        try:
                            result = (
                                execute_with_timeout(job, workspaces[index], job_timeout)
                                if job_timeout is not None else docking_executor.execute(job)
                            )
                        except subprocess.TimeoutExpired:
                            logger.exception("Docking job %s timed out", job["id"])
                            docking_repository.finish(job["id"], error=f"Docking job exceeded its {job_timeout}-second time limit.")
                        except Exception as exc:
                            logger.exception("Docking job %s failed", job["id"])
                            docking_repository.finish(job["id"], error=str(exc) or type(exc).__name__)
                        else:
                            docking_repository.finish(job["id"], result=result)
                            print(f"Job {job['id']} completed.", flush=True)
                        break
                    mep_run = mep_repository.claim()
                    if mep_run:
                        cursor = (index + 1) % len(workspaces)
                        print(f"Running MEP {mep_run['id']}.", flush=True)
                        try:
                            result = (
                                execute_mep_with_timeout(mep_run, workspaces[index], job_timeout)
                                if job_timeout is not None else mep_executor.execute(mep_run)
                            )
                        except subprocess.TimeoutExpired:
                            logger.exception("MEP job %s timed out", mep_run["id"])
                            mep_repository.finish(
                                mep_run["id"],
                                error=f"MEP job exceeded its {job_timeout}-second time limit.",
                                result={
                                    "error_log": (
                                        f"MEP job exceeded its {job_timeout}-second time limit.\n"
                                        "Check var/mep-runs/<run-id>/ for partial NEB logs and artifacts.\n"
                                    ),
                                },
                            )
                        except Exception as exc:
                            logger.exception("MEP job %s failed", mep_run["id"])
                            mep_repository.finish(
                                mep_run["id"],
                                error=str(exc) or type(exc).__name__,
                                result={
                                    "error_log": (
                                        f"{type(exc).__name__}: {str(exc) or type(exc).__name__}\n\n"
                                        f"{traceback.format_exc()}"
                                    ),
                                },
                            )
                        else:
                            mep_repository.finish(mep_run["id"], result=result)
                            print(f"MEP {mep_run['id']} completed.", flush=True)
                        break
                    md_run = md_repository.claim()
                    if md_run:
                        cursor = (index + 1) % len(workspaces)
                        print(f"Running MD {md_run['id']}.", flush=True)
                        try:
                            result = (
                                execute_md_with_timeout(md_run, workspaces[index], job_timeout)
                                if job_timeout is not None else md_executor.execute(md_run)
                            )
                        except subprocess.TimeoutExpired:
                            logger.exception("MD job %s timed out", md_run["id"])
                            md_repository.finish(
                                md_run["id"],
                                error=f"MD job exceeded its {job_timeout}-second time limit.",
                            )
                        except Exception as exc:
                            logger.exception("MD job %s failed", md_run["id"])
                            md_repository.finish(
                                md_run["id"],
                                error=str(exc) or type(exc).__name__,
                            )
                        else:
                            md_repository.finish(md_run["id"], result=result)
                            print(f"MD {md_run['id']} completed.", flush=True)
                        break
                    calculator_run = calculator_repository.claim()
                    if calculator_run:
                        cursor = (index + 1) % len(workspaces)
                        print(f"Running calculator {calculator_run['id']}.", flush=True)
                        try:
                            result = calculator_executor.execute(calculator_run)
                        except Exception as exc:
                            logger.exception("Calculator job %s failed", calculator_run["id"])
                            calculator_repository.finish(
                                calculator_run["id"],
                                error=str(exc) or type(exc).__name__,
                            )
                        else:
                            calculator_repository.finish(calculator_run["id"], result=result)
                            print(f"Calculator {calculator_run['id']} completed.", flush=True)
                        break
                    fep_task = fep_repository.claim() if os.environ.get("MDK_ENABLE_FEP") == "1" else None
                    if fep_task:
                        cursor = (index + 1) % len(workspaces)
                        print(f"Running FEP task {fep_task['id']}.", flush=True)
                        assert job_timeout is not None
                        try:
                            result = execute_fep_with_timeout(fep_task, workspaces[index], job_timeout)
                        except subprocess.TimeoutExpired:
                            logger.exception("FEP task %s timed out", fep_task["id"])
                            fep_repository.finish(
                                fep_task["id"], error=f"FEP task exceeded its {job_timeout}-second time limit."
                            )
                        except Exception as exc:
                            logger.exception("FEP task %s failed", fep_task["id"])
                            fep_repository.finish(fep_task["id"], error=str(exc) or type(exc).__name__)
                        else:
                            fep_repository.finish(fep_task["id"], result=result)
                            print(f"FEP task {fep_task['id']} completed.", flush=True)
                        break
            if args.once:
                return
            if not job:
                time.sleep(2)


if __name__ == "__main__":
    main()
