CALCULATORS = [
    ("gaussian", "Gaussian"),
    ("orca", "ORCA"),
    ("nwchem", "NWChem"),
    ("psi4", "Psi4"),
    ("pyscf", "PySCF"),
    ("xtb", "xTB"),
    ("cp2k", "CP2K"),
    ("vasp", "VASP"),
    ("gpaw", "GPAW"),
    ("espresso", "Quantum ESPRESSO"),
    ("dftb", "DFTB+"),
    ("qchem", "Q-Chem"),
    ("lammps", "LAMMPS"),
    ("turbomole", "Turbomole"),
    ("gamess_us", "GAMESS-US"),
    ("abinit", "ABINIT"),
    ("aims", "FHI-aims"),
    ("castep", "CASTEP"),
    ("mopac", "MOPAC"),
    ("openmolcas", "OpenMolcas"),
    ("dalton", "Dalton"),
    ("cfour", "CFOUR"),
    ("siesta", "SIESTA"),
    ("adf", "SCM ADF"),
    ("terachem", "TeraChem"),
    ("jaguar", "Jaguar"),
    ("quantumatk", "Synopsys QuantumATK"),
    ("mace_off", "MACE-OFF"),
    ("torchani", "TorchANI"),
    ("mace_mp", "MACE-MP"),
    ("chgnet", "CHGNet"),
    ("openmm", "OpenMM"),
    ("uma", "UMA/eSEN"),
    ("matgl", "MatGL"),
    ("mattersim", "MatterSim"),
    ("matlantis", "Matlantis"),
    ("orb", "ORB"),
    ("nequip", "NequIP"),
    ("deepmd", "DeePMD"),
    ("aimnet2", "AIMNet2"),
    ("aceff", "AceFF"),
    ("mlip", "MLIP/ViSNet"),
    ("lightaimd", "LightAIMD"),
    ("ferminet", "FermiNet"),
    ("molpro", "Molpro"),
    ("gromacs", "GROMACS"),
    ("amber", "AMBER"),
]

ENGINE_NAMES = dict(CALCULATORS)
SUPPORTED_ENGINES = tuple(ENGINE_NAMES)
import importlib.util
import logging
import os
import shutil
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)

_PACKAGE_CHECKS = {
    "xtb": ("xtb", "xtb"),
    "gpaw": ("gpaw", None),
    "pyscf": ("pyscf", None),
    "psi4": ("psi4", None),
    "orca": ("orca", "orca"),
    "nwchem": ("nwchem", "nwchem"),
    "cp2k": ("cp2k", "cp2k"),
    "vasp": ("vasp", "vasp"),
    "espresso": ("espresso", "pw.x"),
    "openmm": ("openmm", None),
    "mace_off": ("mace", None),
    "mace_mp": ("mace", None),
    "torchani": ("torchani", None),
    "chgnet": ("chgnet", None),
    "matgl": ("matgl", None),
    "mattersim": ("mattersim", None),
    "orb": ("orb", None),
    "nequip": ("nequip", None),
    "deepmd": ("deepmd", None),
    "aimnet2": ("aimnet2", None),
    "aceff": ("aceff", None),
    "mlip": ("mlip", None),
    "lightaimd": ("lightaimd", None),
    "uma": ("uma", None),
}


def available_engine_ids() -> tuple[str, ...]:
    available = []
    for engine in SUPPORTED_ENGINES:
        if hosted_calculators():
            if engine in {"xtb", "pyscf"} and _hosted_worker_available(engine):
                available.append(engine)
            continue
        check = _PACKAGE_CHECKS.get(engine)
        if check is None:
            continue
        module_name, executable = check
        if importlib.util.find_spec(module_name) is None:
            continue
        if executable is not None and shutil.which(executable) is None:
            continue
        available.append(engine)
    return tuple(available)


def hosted_calculators() -> bool:
    return os.environ.get("MDK_HOSTED_CALCULATORS") == "1"


def _hosted_worker_available(engine: str) -> bool:
    worker_bin = Path(__file__).resolve().parent.parent / ".rdock-env" / "bin"
    python = worker_bin / "python"
    if not python.is_file() or not os.access(python, os.X_OK):
        return False
    if engine == "xtb" and not os.access(worker_bin / "xtb", os.X_OK):
        return False
    try:
        result = subprocess.run(
            [str(python), "-c", "import importlib.util, sys; sys.exit(importlib.util.find_spec(sys.argv[1]) is None)", engine],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("Could not check hosted %s availability: %s", engine, exc)
        return False
    if result.returncode not in (0, 1):
        logger.warning("Hosted %s availability check failed: %s", engine, result.stderr.strip())
    return result.returncode == 0


def _schema(methods, bases, options=None, show_charge=True, show_multiplicity=True, show_nprocs=True):
    return {
        "methods": methods,
        "bases": bases,
        "options": options or [],
        "show_charge": show_charge,
        "show_multiplicity": show_multiplicity,
        "show_nprocs": show_nprocs,
    }


SCHEMAS = {
    "xtb": _schema(["GFN0-xTB", "GFN1-xTB", "GFN2-xTB", "GFN-FF"], ["none"]),
    "adf": _schema(["PBE"], ["TZP"], show_multiplicity=False),
    "terachem": _schema(["HF"], ["STO-3G"], show_multiplicity=False, show_nprocs=False),
    "jaguar": _schema(["HF"], ["STO-3G"], show_multiplicity=False, show_nprocs=False),
    "quantumatk": _schema(["PBE"], ["DZP"], show_charge=False, show_multiplicity=False, show_nprocs=False),
    "matlantis": _schema(["PFP"], ["none"], show_charge=False, show_multiplicity=False, show_nprocs=False,
        options=[
            {"key": "matlantis_model_version", "label": "Model version", "type": "text", "default": "v8.0.0"},
            {"key": "matlantis_allow_remote", "label": "Allow remote geometry", "type": "boolean", "default": False},
        ]),
    "ferminet": _schema(["FermiNet"], ["none", "STO-3G"], show_charge=False,
        options=[
            {"key": "ferminet_iterations", "label": "Iterations", "type": "number", "default": 1000},
            {"key": "ferminet_batch_size", "label": "Batch size", "type": "number", "default": 16},
            {"key": "ferminet_pretrain_iterations", "label": "Pretraining iterations", "type": "number", "default": 1000},
        ]),
    "lightaimd": _schema(["HF"], ["STO-3G"], show_multiplicity=False, show_nprocs=False,
        options=[{"key": "lightaimd_basis_path", "label": "STO-3G basis JSON", "type": "path", "required": True}]),
    "mlip": _schema(["ViSNet"], ["none"], show_charge=False, show_multiplicity=False,
        options=[{"key": "mlip_model_path", "label": "ViSNet model archive", "type": "path", "required": True}]),
    "aceff": _schema(["AceFF-2.0"], ["none"], show_multiplicity=False,
        options=[
            {"key": "aceff_model_path", "label": "AceFF-2.0 checkpoint", "type": "path", "required": True},
            {"key": "aceff_device", "label": "Device", "type": "select", "choices": ["cpu", "cuda"], "default": "cpu"},
        ]),
    "aimnet2": _schema(["AIMNet2"], ["none"], show_multiplicity=False,
        options=[
            {"key": "aimnet2_model_path", "label": "AIMNet2 model", "type": "path", "required": True},
            {"key": "aimnet2_device", "label": "Device", "type": "select", "choices": ["cpu", "cuda"], "default": "cpu"},
        ]),
    "deepmd": _schema(["DeePMD"], ["none"], show_charge=True, show_multiplicity=True,
        options=[{"key": "deepmd_model_path", "label": "DeePMD model", "type": "path", "required": True}]),
    "nequip": _schema(["NequIP"], ["none"],
        options=[
            {"key": "nequip_model_path", "label": "Compiled NequIP model", "type": "path", "required": True},
            {"key": "nequip_device", "label": "Device", "type": "select", "choices": ["cpu", "cuda"], "default": "cpu"},
            {"key": "nequip_energy_units_to_ev", "label": "Energy units per eV", "type": "number", "default": 1},
            {"key": "nequip_length_units_to_angstrom", "label": "Length units per Angstrom", "type": "number", "default": 1},
        ]),
    "orb": _schema(["orb-v3-conservative-inf-omat"], ["none"],
        options=[
            {"key": "orb_model_path", "label": "ORB checkpoint", "type": "path", "required": True},
            {"key": "orb_device", "label": "Device", "type": "select", "choices": ["cpu", "cuda"], "default": "cpu"},
        ]),
    "uma": _schema(["UMA", "eSEN"], ["none"],
        options=[
            {"key": "uma_model_path", "label": "UMA/eSEN checkpoint", "type": "path", "required": True},
            {"key": "uma_task", "label": "Task", "type": "select", "choices": ["omol", "omat", "oc20", "oc22", "oc25", "odac", "omc"], "default": "omol"},
            {"key": "uma_device", "label": "Device", "type": "select", "choices": ["cpu", "cuda"], "default": "cpu"},
        ]),
    "mace_off": _schema(["MACE-OFF23"], ["none"],
        options=[
            {"key": "mace_model_path", "label": "MACE-OFF checkpoint", "type": "path", "required": True},
            {"key": "mace_device", "label": "Device", "type": "select", "choices": ["cpu", "cuda"], "default": "cpu"},
        ]),
    "mace_mp": _schema(["MACE-MP"], ["none"],
        options=[
            {"key": "mace_model_path", "label": "MACE-MP checkpoint", "type": "path", "required": True},
            {"key": "mace_device", "label": "Device", "type": "select", "choices": ["cpu", "cuda"], "default": "cpu"},
        ]),
    "torchani": _schema(["ANI-2x"], ["none"], show_charge=False, show_multiplicity=False,
        options=[{"key": "torchani_device", "label": "Device", "type": "select", "choices": ["cpu", "cuda"], "default": "cpu"}]),
    "chgnet": _schema(["CHGNet"], ["none"], show_charge=False, show_multiplicity=False,
        options=[{"key": "chgnet_device", "label": "Device", "type": "select", "choices": ["cpu", "cuda"], "default": "cpu"}]),
    "openmm": _schema(["OpenMM"], ["none"], show_charge=False, show_multiplicity=False,
        options=[
            {"key": "openmm_system_path", "label": "Serialized System XML", "type": "path", "required": True},
            {"key": "openmm_platform", "label": "Platform", "type": "select", "choices": ["CPU", "Reference", "CUDA", "OpenCL"], "default": "CPU"},
        ]),
    "matgl": _schema(["M3GNet"], ["none"], show_charge=False, show_multiplicity=False,
        options=[
            {"key": "matgl_model_dir", "label": "MatGL model directory", "type": "path", "required": True},
            {"key": "matgl_device", "label": "Device", "type": "select", "choices": ["cpu", "cuda"], "default": "cpu"},
        ]),
    "mattersim": _schema(["MatterSim"], ["none"], show_charge=False, show_multiplicity=False,
        options=[
            {"key": "mattersim_model_path", "label": "MatterSim checkpoint", "type": "path", "required": True},
            {"key": "mattersim_device", "label": "Device", "type": "select", "choices": ["cpu", "cuda"], "default": "cpu"},
        ]),
    "cp2k": _schema(["PBE"], ["DZVP-MOLOPT-SR-GTH"],
        options=[
            {"key": "cp2k_vacuum", "label": "Vacuum padding (Angstrom)", "type": "number", "default": 6},
            {"key": "cp2k_cutoff", "label": "Plane-wave cutoff (Ry)", "type": "number", "default": 400},
            {"key": "cp2k_potential", "label": "GTH pseudopotential", "type": "text", "default": "GTH-PBE"},
        ]),
    "vasp": _schema(["PBE"], ["plane-wave"],
        options=[
            {"key": "vasp_vacuum", "label": "Vacuum padding (Angstrom)", "type": "number", "default": 8},
            {"key": "vasp_cutoff", "label": "Plane-wave cutoff (eV)", "type": "number", "default": 500},
            {"key": "vasp_setups", "label": "Pseudopotential setup", "type": "select", "choices": ["minimal", "recommended"], "default": "recommended"},
        ]),
    "gpaw": _schema(["PBE"], ["grid"],
        options=[
            {"key": "gpaw_vacuum", "label": "Vacuum padding (Angstrom)", "type": "number", "default": 8},
            {"key": "gpaw_grid_spacing", "label": "Grid spacing (Angstrom)", "type": "number", "default": 0.2},
        ]),
    "espresso": _schema(["PBE"], ["plane-wave"],
        options=[
            {"key": "espresso_vacuum", "label": "Vacuum padding (Angstrom)", "type": "number", "default": 8},
            {"key": "espresso_ecutwfc", "label": "Wavefunction cutoff (Ry)", "type": "number", "default": 60},
            {"key": "espresso_ecutrho", "label": "Charge-density cutoff (Ry)", "type": "number", "default": 480},
        ]),
    "dftb": _schema(["SCC-DFTB"], ["slater-koster"],
        options=[
            {"key": "dftb_slako_dir", "label": "Slater-Koster directory", "type": "path", "required": True},
        ]),
    "lammps": _schema(["LJ"], ["none"], show_charge=False, show_multiplicity=False,
        options=[
            {"key": "lammps_epsilon", "label": "LJ epsilon (eV)", "type": "number", "default": 0.0103},
            {"key": "lammps_sigma", "label": "LJ sigma (Angstrom)", "type": "number", "default": 3.4},
            {"key": "lammps_cutoff", "label": "LJ cutoff (Angstrom)", "type": "number", "default": 8.5},
        ]),
    "qchem": _schema(["B3LYP"], ["6-31G"]),
    "gaussian": _schema(["HF", "PBE", "B3LYP"], ["STO-3G", "6-31G", "6-31G*", "def2-SVP"]),
    "orca": _schema(["HF", "PBE", "B3LYP"], ["STO-3G", "6-31G", "def2-SVP"]),
    "nwchem": _schema(["HF", "PBE", "B3LYP"], ["STO-3G", "6-31G", "def2-SVP"]),
    "psi4": _schema(["HF", "PBE", "B3LYP"], ["STO-3G", "6-31G", "def2-SVP"]),
    "pyscf": _schema(["HF", "PBE", "B3LYP"], ["STO-3G", "6-31G", "def2-SVP"]),
    "turbomole": _schema(["PBE"], ["def2-SVP"]),
    "gamess_us": _schema(["HF", "PBE", "B3LYP"], ["STO-3G", "6-31G"]),
    "abinit": _schema(["PBE"], ["plane-wave"],
        options=[
            {"key": "abinit_vacuum", "label": "Vacuum padding (Angstrom)", "type": "number", "default": 6},
            {"key": "abinit_cutoff", "label": "Plane-wave cutoff (Hartree)", "type": "number", "default": 25},
        ]),
    "aims": _schema(["PBE"], ["numeric"], options=[{"key": "aims_species_dir", "label": "FHI-aims species directory", "type": "path", "required": True}]),
    "castep": _schema(["PBE"], ["plane-wave"], options=[{"key": "castep_vacuum", "label": "Vacuum padding (Angstrom)", "type": "number", "default": 6}, {"key": "castep_cutoff", "label": "Plane-wave cutoff (eV)", "type": "number", "default": 500}]),
    "mopac": _schema(["PM7"], ["none"]),
    "openmolcas": _schema(["HF"], ["STO-3G"]),
    "dalton": _schema(["HF"], ["STO-3G"]),
    "cfour": _schema(["CCSD"], ["PVDZ"], options=[{"key": "cfour_genbas", "label": "CFOUR GENBAS basis library", "type": "path", "required": True}]),
    "siesta": _schema(["PBE"], ["DZP"], options=[{"key": "siesta_vacuum", "label": "Vacuum padding (Angstrom)", "type": "number", "default": 6}, {"key": "siesta_mesh_cutoff", "label": "Mesh cutoff (Ry)", "type": "number", "default": 100}]),
    "molpro": _schema(["HF"], ["STO-3G"]),
    "gromacs": _schema(["GROMACS"], ["none"], options=[{"key": "gromacs_tpr_path", "label": "Prepared GROMACS TPR", "type": "path", "required": True}]),
    "amber": _schema(["AMBER"], ["none"], options=[{"key": "amber_topology_path", "label": "Prepared AMBER prmtop", "type": "path", "required": True}]),
}
