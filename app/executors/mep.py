import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

from app import calculator_catalog, jobs


def _execute_mep(run: dict) -> dict:
    from app import worker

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
    if calculator_catalog.hosted_calculators() and (
        calculator_name not in {"emt", "xtb"}
        or config_values.get("model_b64")
        or config_values.get("calculator_executable")
        or config_values.get("calculator_options")
    ):
        raise RuntimeError("The queued MEP run is not allowed in hosted mode.")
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
        calculator = worker.NumericalForceCalculator(config_values, workdir)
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
    analysis = worker.mep_analysis(result, metadata)
    analysis_csv = worker.mep_analysis_csv(analysis)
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


def execute_mep(run: dict) -> dict:
    from app import worker

    return worker._execute_mep(run)
