import hashlib
import json
import shutil
import sys
from dataclasses import fields
from pathlib import Path

from app import calculator_catalog, jobs


def _execute_calculator(run: dict) -> dict:
    try:
        from ase_calculator_workflows import (
            SinglePointConfig,
            read_geometry,
            run_single_point,
        )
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
    if calculator_catalog.hosted_calculators() and (
        config_values["engine"] not in {"xtb", "pyscf"}
        or config_values["executable"] != "server-managed"
        or config_values.get("model_b64")
        or config_values.get("options")
        or config_values["nprocs"] != 1
    ):
        raise RuntimeError("The queued calculator run is not allowed in hosted mode.")
    model_b64 = config_values.get("model_b64")
    model_path = workdir / (config_values.get("model_filename") or "trusted-model")
    if model_b64:
        model_path.write_bytes(model_b64.encode("latin1"))

    options = config_values.get("options") or {}
    allowed = {field.name for field in fields(SinglePointConfig)}
    filtered_options = {key: value for key, value in options.items() if key in allowed}
    engine = config_values["engine"]
    executable = config_values["executable"]
    if executable == "server-managed":
        if engine == "pyscf":
            executable = sys.executable
        elif engine == "xtb":
            executable = shutil.which("xtb")
            if executable is None:
                raise RuntimeError("The server-managed xTB executable is unavailable.")
        else:
            raise RuntimeError("Unsupported server-managed calculator.")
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
        executable=executable,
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
    from app import worker

    return worker._execute_calculator(run)
