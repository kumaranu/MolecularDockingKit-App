from __future__ import annotations

import base64
import importlib.util
import io
import json
import logging
import math
import os
import shutil
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from rdkit import Chem, rdBase
from rdkit.Chem import AllChem, DataStructs, Draw

from MolecularDockingKit.drug_properties import calculate_drug_properties
from qsar_models.descriptors import DescriptorCalculator
from app import admet, auth, benchmark_cases, calculator_catalog, fep, jobs, targets
from app.adapters.filesystem_mep_artifacts import FilesystemMEPArtifactStore
from app.adapters.sqlite_mep_repository import SQLiteMEPRepository
from app.adapters.filesystem_calculator_artifacts import FilesystemCalculatorArtifactStore
from app.adapters.sqlite_calculator_repository import SQLiteCalculatorRepository
from app.adapters.filesystem_md_artifacts import FilesystemMDArtifactStore
from app.adapters.sqlite_md_repository import SQLiteMDRepository
from app.use_cases import mep as mep_use_cases
from app.use_cases import calculator as calculator_use_cases
from app.use_cases import md as md_use_cases
from app.adapters.filesystem_docking_artifacts import FilesystemDockingArtifactStore
from app.adapters.sqlite_docking_repository import SQLiteDockingRepository
from app.use_cases import docking as docking_use_cases
from app.adapters.filesystem_fep_artifacts import FilesystemFEPArtifactStore
from app.adapters.sqlite_fep_repository import SQLiteFEPRepository
from app.use_cases import fep as fep_use_cases
from app.adapters.sqlite_project_repository import SQLiteProjectRepository
from app.use_cases import projects as project_use_cases

ROOT = Path(__file__).resolve().parent.parent
MAX_PUBLIC_TARGET_BYTES = 100_000_000
app = FastAPI(title="Molecular Investigation Demo", version="0.1.0")
mep_repository = SQLiteMEPRepository()
mep_artifacts = FilesystemMEPArtifactStore()
calculator_repository = SQLiteCalculatorRepository()
calculator_artifacts = FilesystemCalculatorArtifactStore()
md_repository = SQLiteMDRepository()
md_artifacts = FilesystemMDArtifactStore()
docking_repository = SQLiteDockingRepository()
docking_artifacts = FilesystemDockingArtifactStore()
fep_repository = SQLiteFEPRepository()
fep_artifacts = FilesystemFEPArtifactStore()
project_repository = SQLiteProjectRepository()
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
if auth.account_mode():
    auth.configure_account(app)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError) -> Response:
    if "MDK_PUBLIC_ORIGIN" not in os.environ:
        return await request_validation_exception_handler(request, exc)
    errors = [{key: value for key, value in error.items() if key != "input"} for error in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": jsonable_encoder(errors)})


EXAMPLE = [
    {"name": "Dasatinib", "smiles": "CC1=NC(NC2=NC=C(S2)C(=O)NC2=C(C)C=CC=C2Cl)=CC(=N1)N1CCN(CCO)CC1"},
    {"name": "Erlotinib", "smiles": "COCCOC1=C(OCCOC)C=C2C(NC3=CC=CC(=C3)C#C)=NC=NC2=C1"},
    {"name": "Imatinib", "smiles": "CN1CCN(CC2=CC=C(C=C2)C(=O)NC2=CC(NC3=NC=CC(=N3)C3=CN=CC=C3)=C(C)C=C2)CC1"},
    {"name": "Acetaminophen", "smiles": "CC(=O)NC1=CC=C(O)C=C1"},
]


class Compound(BaseModel):
    name: str = Field(min_length=1)
    smiles: str = Field(min_length=1)


class AnalysisRequest(BaseModel):
    compounds: Annotated[list[Compound], Field(min_length=1)]
    similarity: bool = True
    include_admet: bool = False
    target_id: str = "3sxr"


class DockingRequest(BaseModel):
    compound: Compound


class ProjectRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    target_id: str = "3sxr"


class ProjectCompounds(BaseModel):
    compounds: list[Compound]


class DockingBatch(BaseModel):
    compounds: Annotated[list[Compound], Field(min_length=1)]


class MDRunRequest(BaseModel):
    compound: Compound
    steps: int = Field(default=1000, ge=1, le=10000)
    timestep_fs: float = Field(default=0.5, gt=0, le=5)
    temperature_k: float = Field(default=300, gt=0, le=2000)
    friction_per_fs: float = Field(default=0.01, gt=0, le=10)
    sample_interval: int = Field(default=10, ge=1, le=100)
    seed: int = Field(default=42, ge=0, le=2**31 - 1)


class MEPRunRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    reactant_xyz: str = Field(min_length=1)
    product_xyz: str = Field(min_length=1)
    images: int = Field(default=7, ge=3, le=31)
    fmax: float = Field(default=0.05, gt=0, le=10)
    steps: int = Field(default=500, ge=1, le=5000)
    spring: float = Field(default=0.1, gt=0, le=10)
    interpolation: Literal["linear", "idpp"] = "linear"
    climb: bool = True
    calculator: Literal[
        "emt", "mace", "xtb", "gaussian", "orca", "nwchem", "psi4", "pyscf",
        "cp2k", "vasp", "gpaw", "espresso", "dftb", "qchem", "lammps",
        "turbomole", "gamess_us", "abinit", "aims", "castep", "mopac",
        "openmolcas", "dalton", "cfour", "siesta", "adf", "terachem",
        "jaguar", "quantumatk", "mace_off", "torchani", "mace_mp",
        "chgnet", "openmm", "uma", "matgl", "mattersim", "matlantis",
        "orb", "nequip", "deepmd", "aimnet2", "aceff", "mlip",
        "lightaimd", "ferminet", "molpro", "gromacs", "amber",
    ] = "emt"
    model_b64: str | None = None
    model_filename: str | None = Field(default=None, max_length=255)
    xtb_method: Literal["GFN0-xTB", "GFN1-xTB", "GFN2-xTB", "GFN-FF"] = "GFN2-xTB"
    calculator_executable: str = Field(default="", max_length=500)
    calculator_method: str = Field(default="PBE", max_length=100)
    calculator_basis: str = Field(default="none", max_length=100)
    calculator_charge: int = Field(default=0, ge=-100, le=100)
    calculator_multiplicity: int = Field(default=1, ge=1, le=20)
    calculator_nprocs: int = Field(default=1, ge=1, le=64)
    calculator_options: dict[str, str | int | float | bool] = Field(default_factory=dict)


class CalculatorRunRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    geometry_xyz: str = Field(min_length=1)
    engine: Literal[
        "gaussian", "orca", "nwchem", "psi4", "pyscf", "xtb", "cp2k", "vasp",
        "gpaw", "espresso", "dftb", "qchem", "lammps", "turbomole", "gamess_us",
        "abinit", "aims", "castep", "mopac", "openmolcas", "dalton", "cfour",
        "siesta", "adf", "terachem", "jaguar", "quantumatk", "mace_off",
        "torchani", "mace_mp", "chgnet", "openmm", "uma", "matgl", "mattersim",
        "matlantis", "orb", "nequip", "deepmd", "aimnet2", "aceff", "mlip",
        "lightaimd", "ferminet", "molpro", "gromacs", "amber",
    ]
    executable: str = Field(min_length=1, max_length=500)
    method: str = Field(min_length=1, max_length=100)
    basis: str = Field(min_length=1, max_length=100)
    charge: int = Field(default=0, ge=-100, le=100)
    multiplicity: int = Field(default=1, ge=1, le=20)
    nprocs: int = Field(default=1, ge=1, le=64)
    model_b64: str | None = None
    model_filename: str | None = Field(default=None, max_length=255)
    options: dict[str, str | int | float | bool] = Field(default_factory=dict)


class FEPPlanRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    protein: str = Field(min_length=1, max_length=fep.MAX_INPUT_BYTES)
    ligands: str = Field(min_length=1, max_length=fep.MAX_INPUT_BYTES)
    repeats: int = Field(default=3, ge=2, le=10)


class FEPLegRequest(BaseModel):
    index: int = Field(ge=0, le=199)
    reviewed: Literal[True]


class CustomTargetRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    receptor: str = Field(min_length=1)
    receptor_format: Literal["pdb", "mol2"]
    ligand: str = Field(min_length=1)
    ligand_format: Literal["sdf", "mol2"]
    preparation: Literal["automatic", "prepared"]
    chain: str | None = Field(default=None, max_length=1)


def require_local_jobs() -> None:
    if os.environ.get("MDK_ENABLE_LOCAL_JOBS") != "1":
        raise HTTPException(503, "Local docking is disabled. See the README for setup.")


def split_xyz_frames(path_xyz: str) -> list[str]:
    lines = path_xyz.strip().splitlines()
    frames = []
    index = 0
    while index < len(lines):
        if not lines[index].strip():
            index += 1
            continue
        try:
            atom_count = int(lines[index].strip())
        except ValueError as exc:
            raise HTTPException(422, "The MEP path is not valid XYZ data.") from exc
        end = index + atom_count + 2
        if end > len(lines):
            raise HTTPException(422, "The MEP path contains an incomplete XYZ frame.")
        frames.append("\n".join(lines[index:end]) + "\n")
        index = end
    return frames


if not auth.account_mode():
    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/example")
def example() -> dict:
    return {
        "target": "BMX kinase, PDB 3SXR",
        "target_url": "https://www.rcsb.org/structure/3SXR",
        "compounds": EXAMPLE,
    }


@app.get("/api/docking")
def docking_availability() -> dict:
    return {
        "enabled": os.environ.get("MDK_ENABLE_LOCAL_JOBS") == "1",
        "timeout_seconds": os.environ.get("MDK_JOB_TIMEOUT_SECONDS"),
        "cpu_seconds": os.environ.get("MDK_JOB_CPU_SECONDS"),
        "address_space_mb": os.environ.get("MDK_JOB_MAX_RSS_MB"),
        "output_mb": os.environ.get("MDK_JOB_MAX_OUTPUT_MB"),
        "account_storage_limit_bytes": os.environ.get(
            "MDK_ACCOUNT_STORAGE_LIMIT_BYTES"
        ),
    }


@app.get("/api/md")
def md_availability() -> dict:
    try:
        import ase_md_workflows  # noqa: F401
        available = True
    except ImportError:
        available = False
    return {
        "enabled": os.environ.get("MDK_ENABLE_LOCAL_JOBS") == "1" and available,
        "available": available,
        "limitations": [
            "Isolated-molecule vacuum MD only.",
            "No solvent, protein, periodic boundaries, or binding free energy.",
            "MMFF94 and default settings require scientific review.",
        ],
    }


@app.get("/api/mep")
def mep_availability() -> dict:
    try:
        import ase_ts_mep_workflows  # noqa: F401
        available = True
    except ImportError:
        available = False
    try:
        import mace  # noqa: F401
        mace_available = True
    except ImportError:
        mace_available = False
    xtb_available = False
    try:
        import xtb  # noqa: F401
        xtb_available = True
    except ImportError:
        xtb_site = os.environ.get("MDK_XTB_PYTHON_SITE")
        if xtb_site:
            xtb_available = Path(xtb_site).is_dir()
    default_model = Path(
        os.environ.get(
            "MDK_MACE_MODEL",
            str(ROOT / "models" / "MACE_model_cpu_double.model"),
        )
    ).resolve()
    default_model_available = mace_available and default_model.is_file()
    return {
        "enabled": os.environ.get("MDK_ENABLE_LOCAL_JOBS") == "1" and available,
        "available": available,
        "mace_available": mace_available,
        "default_mace_model_available": default_model_available,
        "xtb_available": xtb_available,
        "limitations": [
            "Isolated-system NEB/CI-NEB only.",
            "Endpoints are not optimized or vibrationally verified by this workflow.",
            "Convergence is not proof of a transition state or validated reaction barrier.",
        ],
    }


@app.get("/api/calculators")
def calculator_availability() -> dict:
    available = importlib.util.find_spec("ase_calculator_workflows") is not None
    return {
        "enabled": os.environ.get("MDK_ENABLE_LOCAL_JOBS") == "1" and available,
        "available": available,
        "engines": [
            {"id": engine, "name": name, "schema": calculator_catalog.SCHEMAS.get(engine, {
                "methods": ["PBE"],
                "bases": ["none"],
                "options": [],
                "show_charge": True,
                "show_multiplicity": True,
                "show_nprocs": True,
            })}
            for engine, name in calculator_catalog.CALCULATORS
        ],
        "limitations": [
            "Single-point energies only; these runs do not produce NEB forces.",
            "External engines require their own executables, licenses, models, bases, or environment.",
            "Results require convergence and scientific validation; package availability is not proof of an engine install.",
        ],
    }


@app.get("/api/fep")
def fep_availability() -> dict:
    available = importlib.util.find_spec("fep_workflows") is not None
    backend_available = shutil.which("openfe") is not None
    timeout = os.environ.get("MDK_JOB_TIMEOUT_SECONDS", "")
    timeout_available = timeout.isascii() and timeout.isdecimal() and int(timeout) > 0
    return {
        "enabled": (
            os.environ.get("MDK_ENABLE_LOCAL_JOBS") == "1"
            and os.environ.get("MDK_ENABLE_FEP") == "1"
            and available and backend_available and timeout_available
        ),
        "available": available,
        "backend_available": backend_available,
        "timeout_configured": timeout_available,
        "limitations": [
            "Research use only; FEP workflows and results are not scientifically validated.",
            "Prepared aligned protein and ligand structures require expert review.",
            "Successful jobs do not establish convergence or experimental binding affinity.",
        ],
    }


def require_fep() -> None:
    require_local_jobs()
    if not fep_availability()["enabled"]:
        raise HTTPException(503, "FEP is disabled or its package, OpenFE, or worker timeout is unavailable.")


def fep_queue(project_id: str, name: str, kind: str, payload: dict, **kwargs) -> dict:
    try:
        task_id = fep_use_cases.submit_fep(
            fep_repository,
            project_id,
            name,
            kind,
            payload,
            **kwargs,
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    except jobs.DailyJobLimitExceeded as exc:
        raise HTTPException(429, str(exc)) from exc
    except jobs.StorageLimitExceeded as exc:
        raise HTTPException(413, str(exc)) from exc
    return {"id": task_id, "status": "queued"}


@app.post("/api/projects/{project_id}/fep/plans", status_code=202)
def submit_fep_plan(project_id: str, request: FEPPlanRequest) -> dict:
    require_fep()
    try:
        fep.validate_inputs(request.protein, request.ligands)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return fep_queue(project_id, request.name, "plan", {
        "protein": request.protein, "ligands": request.ligands, "repeats": request.repeats,
    })


@app.get("/api/projects/{project_id}/fep/tasks")
def fep_tasks(project_id: str) -> list[dict]:
    require_local_jobs()
    return fep_use_cases.list_fep_tasks(fep_repository, project_id)


@app.get("/api/fep/tasks/{task_id}")
def fep_task(task_id: str) -> dict:
    require_local_jobs()
    task = fep_use_cases.get_fep_task(fep_repository, task_id)
    if task is None:
        raise HTTPException(404, "FEP task not found.")
    return task


@app.post("/api/fep/plans/{plan_id}/legs", status_code=202)
def submit_fep_leg(plan_id: str, request: FEPLegRequest) -> dict:
    require_fep()
    plan = fep_task(plan_id)
    return fep_queue(
        plan["project_id"], plan["name"], "leg", {},
        plan_id=plan_id, leg_index=request.index,
    )


@app.post("/api/fep/plans/{plan_id}/gather", status_code=202)
def submit_fep_gather(plan_id: str) -> dict:
    require_fep()
    plan = fep_task(plan_id)
    return fep_queue(plan["project_id"], plan["name"], "gather", {}, plan_id=plan_id)


@app.delete("/api/fep/tasks/{task_id}", status_code=204)
def delete_fep_task(task_id: str) -> Response:
    require_local_jobs()
    try:
        deleted = fep_repository.delete(task_id)
    except jobs.AccountDataConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    if not deleted:
        raise HTTPException(404, "FEP task not found.")
    return Response(status_code=204)


def fep_file(path: Path, filename: str, media_type: str) -> FileResponse:
    root = (jobs.data_dir() / "fep-runs").resolve()
    if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root):
        raise HTTPException(404, "FEP artifact not found.")
    return FileResponse(
        path, media_type=media_type, filename=filename, headers={"Cache-Control": "no-store"}
    )


@app.get("/api/fep/plans/{plan_id}/transformations/{index}")
def download_fep_transformation(plan_id: str, index: int) -> FileResponse:
    plan = fep_task(plan_id)
    if plan["kind"] != "plan" or plan["status"] != "completed":
        raise HTTPException(404, "Completed FEP plan not found.")
    try:
        path = fep.transformation_path(plan, index)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(404, str(exc)) from exc
    return fep_file(path, path.name, "application/json")


@app.get("/api/fep/tasks/{task_id}/artifact/{artifact}")
def download_fep_artifact(task_id: str, artifact: str) -> FileResponse:
    task = fep_task(task_id)
    if task["status"] != "completed":
        raise HTTPException(404, "Completed FEP artifact not found.")
    paths = {
        ("plan", "network"): ("network/ligand_network.graphml", "application/graphml+xml"),
        ("plan", "manifest"): ("network/fep-workflows.json", "application/json"),
        ("leg", "result"): ("run/result.json", "application/json"),
        ("leg", "manifest"): ("run/fep-workflows.json", "application/json"),
        ("gather", "result"): ("ddg.tsv", "text/tab-separated-values"),
    }
    entry = paths.get((task["kind"], artifact))
    if entry is None:
        raise HTTPException(404, "FEP artifact not found.")
    path = fep.task_dir(task_id) / entry[0]
    return fep_file(path, f"fep-{task_id}-{path.name}", entry[1])


@app.post("/api/projects/{project_id}/calculator/runs", status_code=202)
def submit_calculator_run(project_id: str, request: CalculatorRunRequest) -> dict:
    require_local_jobs()
    schema = calculator_catalog.SCHEMAS.get(request.engine)
    if schema:
        if request.method not in schema["methods"]:
            raise HTTPException(422, f"{calculator_catalog.ENGINE_NAMES[request.engine]} requires method one of: {', '.join(schema['methods'])}.")
        if request.basis not in schema["bases"]:
            raise HTTPException(422, f"{calculator_catalog.ENGINE_NAMES[request.engine]} requires basis one of: {', '.join(schema['bases'])}.")
        allowed_options = {option["key"] for option in schema["options"]}
        unknown_options = set(request.options) - allowed_options
        if unknown_options:
            raise HTTPException(422, f"Unsupported options for {request.engine}: {', '.join(sorted(unknown_options))}.")
    model_b64 = None
    if request.model_b64:
        try:
            model_b64 = base64.b64decode(request.model_b64, validate=True).decode("latin1")
        except Exception as exc:
            raise HTTPException(422, "The calculator model file could not be decoded.") from exc
    config = {
        "engine": request.engine,
        "executable": request.executable,
        "method": request.method,
        "basis": request.basis,
        "charge": request.charge,
        "multiplicity": request.multiplicity,
        "nprocs": request.nprocs,
        "model_b64": model_b64,
        "model_filename": Path(request.model_filename).name if request.model_filename else None,
        "options": request.options,
    }
    try:
        run_id = calculator_use_cases.submit_calculator(
            calculator_repository,
            project_id,
            request.name,
            request.geometry_xyz,
            config,
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except jobs.DailyJobLimitExceeded as exc:
        raise HTTPException(429, str(exc)) from exc
    return {"id": run_id, "status": "queued"}


@app.get("/api/projects/{project_id}/calculator/runs")
def calculator_runs(project_id: str) -> list[dict]:
    require_local_jobs()
    return calculator_use_cases.list_calculator_runs(calculator_repository, project_id)


@app.get("/api/calculator/runs/{run_id}")
def calculator_run(run_id: str) -> dict:
    require_local_jobs()
    run = calculator_use_cases.get_calculator_run(calculator_repository, run_id)
    if run is None:
        raise HTTPException(404, "Calculator run not found.")
    return run


@app.get("/api/calculator/runs/{run_id}/result")
def calculator_run_result(run_id: str) -> Response:
    require_local_jobs()
    run = calculator_use_cases.get_full_calculator_run(calculator_repository, run_id)
    if run is None or run["status"] != "completed":
        raise HTTPException(404, "Completed calculator result not found.")
    result = run["result"]
    if not result:
        raise HTTPException(404, "Calculator result not found.")
    return Response(
        json.dumps(result, indent=2) + "\n",
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="calculator-{run_id}-result.json"'},
    )


@app.post("/api/projects/{project_id}/mep/runs", status_code=202)
def submit_mep_run(project_id: str, request: MEPRunRequest) -> dict:
    require_local_jobs()
    model_b64 = None
    if request.model_b64:
        try:
            model_b64 = base64.b64decode(request.model_b64, validate=True).decode("latin1")
        except Exception as exc:
            raise HTTPException(422, "The MACE model file could not be decoded.") from exc
    config = {
        "images": request.images,
        "fmax": request.fmax,
        "steps": request.steps,
        "spring": request.spring,
        "interpolation": request.interpolation,
        "climb": request.climb,
        "calculator": request.calculator,
        "model_b64": model_b64,
        "xtb_method": request.xtb_method,
        "calculator_executable": request.calculator_executable,
        "calculator_method": request.calculator_method,
        "calculator_basis": request.calculator_basis,
        "calculator_charge": request.calculator_charge,
        "calculator_multiplicity": request.calculator_multiplicity,
        "calculator_nprocs": request.calculator_nprocs,
        "calculator_options": request.calculator_options,
    }
    try:
        run_id = mep_use_cases.submit_mep(
            mep_repository,
            project_id,
            request.name,
            request.reactant_xyz,
            request.product_xyz,
            config,
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except jobs.DailyJobLimitExceeded as exc:
        raise HTTPException(429, str(exc)) from exc
    return {"id": run_id, "status": "queued"}


@app.get("/api/projects/{project_id}/mep/runs")
def mep_runs(project_id: str) -> list[dict]:
    require_local_jobs()
    return mep_use_cases.list_mep_runs(mep_repository, project_id)


@app.get("/api/mep/runs/{run_id}")
def mep_run(run_id: str) -> dict:
    require_local_jobs()
    run = mep_use_cases.get_mep_run(mep_repository, run_id)
    if run is None:
        raise HTTPException(404, "MEP run not found.")
    return run


@app.post("/api/projects/{project_id}/md/runs", status_code=202)
def submit_md_run(project_id: str, request: MDRunRequest) -> dict:
    require_local_jobs()
    compound = validate_docking_compound(request.compound)
    config = {
        "steps": request.steps,
        "timestep_fs": request.timestep_fs,
        "temperature_k": request.temperature_k,
        "friction_per_fs": request.friction_per_fs,
        "sample_interval": request.sample_interval,
        "seed": request.seed,
    }
    try:
        run_id = md_use_cases.submit_md(
            md_repository,
            project_id,
            compound["name"],
            compound["smiles"],
            config,
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except jobs.DailyJobLimitExceeded as exc:
        raise HTTPException(429, str(exc)) from exc
    return {"id": run_id, "status": "queued"}


@app.get("/api/projects/{project_id}/md/runs")
def md_runs(project_id: str) -> list[dict]:
    require_local_jobs()
    return md_use_cases.list_md_runs(md_repository, project_id)


@app.get("/api/md/runs/{run_id}")
def md_run(run_id: str) -> dict:
    require_local_jobs()
    run = md_use_cases.get_md_run(md_repository, run_id)
    if run is None:
        raise HTTPException(404, "MD run not found.")
    return run


@app.get("/api/md/runs/{run_id}/trajectory")
def md_trajectory(run_id: str) -> Response:
    require_local_jobs()
    run = md_use_cases.get_full_md_run(md_repository, run_id)
    if run is None or run["status"] != "completed":
        raise HTTPException(404, "Completed MD trajectory not found.")
    trajectory = run["result"].get("trajectory_sdf") if run["result"] else None
    if not trajectory:
        raise HTTPException(404, "MD trajectory not found.")
    return Response(
        trajectory,
        media_type="chemical/x-mdl-sdfile",
        headers={"Content-Disposition": f'attachment; filename="md-{run_id}-trajectory.sdf"'},
    )


@app.get("/api/md/runs/{run_id}/final")
def md_final(run_id: str) -> Response:
    require_local_jobs()
    run = md_use_cases.get_full_md_run(md_repository, run_id)
    if run is None or run["status"] != "completed":
        raise HTTPException(404, "Completed MD result not found.")
    final_sdf = run["result"].get("final_sdf") if run["result"] else None
    if not final_sdf:
        raise HTTPException(404, "Final MD structure not found.")
    return Response(
        final_sdf,
        media_type="chemical/x-mdl-sdfile",
        headers={"Content-Disposition": f'attachment; filename="md-{run_id}-final.sdf"'},
    )


@app.get("/api/md/runs/{run_id}/energies")
def md_energies(run_id: str) -> Response:
    require_local_jobs()
    run = md_use_cases.get_full_md_run(md_repository, run_id)
    if run is None or run["status"] != "completed":
        raise HTTPException(404, "Completed MD result not found.")
    energies = run["result"].get("energies_csv") if run["result"] else None
    if not energies:
        raise HTTPException(404, "MD energy data not found.")
    return Response(
        energies,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="md-{run_id}-energies.csv"'},
    )


@app.get("/api/md/runs/{run_id}/frame/{frame_index}/svg")
def md_frame_svg(run_id: str, frame_index: int) -> Response:
    require_local_jobs()
    run = md_use_cases.get_full_md_run(md_repository, run_id)
    if run is None or run["status"] != "completed":
        raise HTTPException(404, "Completed MD trajectory not found.")
    trajectory = run["result"].get("trajectory_sdf") if run["result"] else None
    if not trajectory:
        raise HTTPException(404, "MD trajectory not found.")
    frames = [frame for frame in trajectory.split("$$$$") if frame.strip()]
    if frame_index < 0 or frame_index >= len(frames):
        raise HTTPException(404, "MD trajectory frame not found.")
    molecule = Chem.MolFromMolBlock(frames[frame_index].strip(), removeHs=False)
    if molecule is None:
        raise HTTPException(422, "MD trajectory frame could not be rendered.")
    drawing = Draw.MolDraw2DSVG(700, 420)
    drawing.DrawMolecule(molecule)
    drawing.FinishDrawing()
    return Response(
        drawing.GetDrawingText(),
        media_type="image/svg+xml",
        headers={"Cache-Control": "private, max-age=3600"},
    )


@app.get("/api/md/runs/{run_id}/frame/{frame_index}/sdf")
def md_frame_sdf(run_id: str, frame_index: int) -> Response:
    require_local_jobs()
    run = md_use_cases.get_full_md_run(md_repository, run_id)
    if run is None or run["status"] != "completed":
        raise HTTPException(404, "Completed MD trajectory not found.")
    trajectory = run["result"].get("trajectory_sdf") if run["result"] else None
    if not trajectory:
        raise HTTPException(404, "MD trajectory not found.")
    frames = [frame for frame in trajectory.split("$$$$") if frame.strip()]
    if frame_index < 0 or frame_index >= len(frames):
        raise HTTPException(404, "MD trajectory frame not found.")
    molecule = Chem.MolFromMolBlock(frames[frame_index].strip(), removeHs=False)
    if molecule is None:
        raise HTTPException(422, "MD trajectory frame could not be parsed.")
    sdf = Chem.MolToMolBlock(molecule) + "\n$$$$\n"
    return Response(
        sdf,
        media_type="chemical/x-mdl-sdfile",
        headers={"Cache-Control": "private, max-age=3600"},
    )


@app.get("/api/mep/runs/{run_id}/path")
def mep_path(run_id: str) -> Response:
    require_local_jobs()
    run = mep_use_cases.get_full_mep_run(mep_repository, run_id)
    if run is None or run["status"] != "completed":
        raise HTTPException(404, "Completed MEP path not found.")
    path_xyz = run["result"].get("path_xyz") if run["result"] else None
    if not path_xyz:
        raise HTTPException(404, "MEP path not found.")
    return Response(
        path_xyz,
        media_type="chemical/x-xyz",
        headers={"Content-Disposition": f'attachment; filename="mep-{run_id}-path.xyz"'},
    )


@app.get("/api/mep/runs/{run_id}/energies")
def mep_energies(run_id: str) -> Response:
    require_local_jobs()
    run = mep_use_cases.get_full_mep_run(mep_repository, run_id)
    if run is None or run["status"] != "completed":
        raise HTTPException(404, "Completed MEP result not found.")
    energies = run["result"].get("energies_csv") if run["result"] else None
    if not energies:
        raise HTTPException(404, "MEP energy data not found.")
    return Response(
        energies,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="mep-{run_id}-energies.csv"'},
    )


@app.get("/api/mep/runs/{run_id}/analysis")
def mep_analysis(run_id: str) -> Response:
    require_local_jobs()
    run = mep_use_cases.get_full_mep_run(mep_repository, run_id)
    if run is None or run["status"] != "completed":
        raise HTTPException(404, "Completed MEP result not found.")
    analysis = run["result"].get("analysis_csv") if run["result"] else None
    if not analysis:
        raise HTTPException(404, "MEP analysis data not found.")
    return Response(
        analysis,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="mep-{run_id}-analysis.csv"'},
    )


@app.get("/api/mep/runs/{run_id}/metadata")
def mep_metadata(run_id: str) -> Response:
    require_local_jobs()
    run = mep_use_cases.get_full_mep_run(mep_repository, run_id)
    if run is None or run["status"] != "completed":
        raise HTTPException(404, "Completed MEP metadata not found.")
    metadata = run["result"].get("metadata") if run["result"] else None
    if not metadata:
        raise HTTPException(404, "MEP metadata not found.")
    return Response(
        json.dumps(metadata),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="mep-{run_id}-metadata.json"'},
    )


@app.get("/api/mep/runs/{run_id}/error-log")
def mep_error_log(run_id: str) -> Response:
    require_local_jobs()
    run = mep_use_cases.get_full_mep_run(mep_repository, run_id)
    if run is None:
        raise HTTPException(404, "MEP run not found.")
    sections = [f"MEP run: {run_id}", f"Status: {run['status']}"]
    if run.get("error"):
        sections.append(f"\nWorker error:\n{run['error']}")
    result = run.get("result") if run["result"] else None
    if result and result.get("error_log"):
        sections.append(f"\nWorker traceback:\n{result['error_log']}")
    workdir = mep_artifacts.run_directory(run_id)
    if workdir.is_dir():
        sections.append(f"\nStored run directory:\n{workdir}")
        for name in ("error.log", "neb.log", "climb.log", "metadata.json"):
            path = workdir / "neb-output" / name
            if not path.is_file():
                path = workdir / name
            if path.is_file():
                sections.append(f"\n--- {name} ---\n{path.read_text(encoding='utf-8', errors='replace')}")
    text = "\n".join(sections).strip() + "\n"
    return Response(
        text,
        media_type="text/plain",
        headers={"Content-Disposition": f'attachment; filename="mep-{run_id}-error.log"'},
    )


@app.get("/api/mep/runs/{run_id}/frame/{frame_index}/xyz")
def mep_frame_xyz(run_id: str, frame_index: int) -> Response:
    require_local_jobs()
    run = mep_use_cases.get_full_mep_run(mep_repository, run_id)
    if run is None or run["status"] != "completed":
        raise HTTPException(404, "Completed MEP path not found.")
    path_xyz = run["result"].get("path_xyz") if run["result"] else None
    if not path_xyz:
        raise HTTPException(404, "MEP path not found.")
    frames = split_xyz_frames(path_xyz)
    if frame_index < 0 or frame_index >= len(frames):
        raise HTTPException(404, "MEP path frame not found.")
    return Response(
        frames[frame_index],
        media_type="chemical/x-xyz",
        headers={"Cache-Control": "private, max-age=3600"},
    )


@app.get("/api/admet")
def admet_availability() -> dict:
    return admet.availability()


@app.get("/api/benchmark-cases")
def benchmark_case_catalog() -> list[dict[str, str]]:
    return benchmark_cases.list_cases()


@app.get("/api/targets")
def target_catalog() -> list[dict[str, str]]:
    return targets.list_targets(include_custom=os.environ.get("MDK_ENABLE_LOCAL_JOBS") == "1")


@app.post("/api/targets/custom", status_code=201)
def create_custom_target(request: CustomTargetRequest) -> dict:
    require_local_jobs()
    if "MDK_PUBLIC_ORIGIN" in os.environ and (
        len(request.receptor) + len(request.ligand) > MAX_PUBLIC_TARGET_BYTES
        or len(request.receptor.encode("utf-8")) + len(request.ligand.encode("utf-8")) > MAX_PUBLIC_TARGET_BYTES
    ):
        raise HTTPException(413, "The combined receptor and ligand must not exceed 100 MB.")
    name = request.name.strip()
    if not name or not name.isprintable():
        raise HTTPException(422, "A printable target name is required.")
    if request.preparation == "automatic":
        if request.receptor_format != "pdb":
            raise HTTPException(422, "Automatic preparation requires a PDB receptor.")
        atoms = [line for line in request.receptor.splitlines() if line.startswith(("ATOM  ", "HETATM"))]
        if not atoms:
            raise HTTPException(422, "The receptor PDB contains no atoms.")
        if request.chain and not any(line[21:22] == request.chain for line in atoms):
            raise HTTPException(422, "The selected chain was not found in the receptor.")
    else:
        if request.receptor_format != "mol2" or request.chain:
            raise HTTPException(422, "Prepared receptors must be MOL2 files with chains selected beforehand.")
        if "@<TRIPOS>MOLECULE" not in request.receptor or "@<TRIPOS>ATOM" not in request.receptor:
            raise HTTPException(422, "The prepared receptor is not a MOL2 file.")
    if request.ligand_format == "sdf":
        supplier = Chem.ForwardSDMolSupplier(io.BytesIO(request.ligand.encode()), removeHs=False)
        molecules = list(supplier)
    else:
        molecules = [Chem.MolFromMol2Block(request.ligand, sanitize=False, removeHs=False)]
    if len(molecules) != 1 or molecules[0] is None or molecules[0].GetNumConformers() != 1:
        raise HTTPException(422, "Provide one reference ligand with 3D coordinates in SDF or MOL2 format.")
    conformer = molecules[0].GetConformer()
    if not conformer.Is3D() or not all(
        math.isfinite(value) for position in conformer.GetPositions() for value in position
    ):
        raise HTTPException(422, "The reference ligand must have finite 3D coordinates.")
    target_id = jobs.create_custom_target(
        name, request.receptor, request.receptor_format, request.ligand,
        request.ligand_format, request.preparation, request.chain or None,
    )
    target = targets.get_target(target_id)
    if target is None:
        raise RuntimeError("The newly created target could not be read.")
    return target


@app.get("/api/targets/{target_id}/input/{kind}")
def target_input(target_id: str, kind: str) -> Response:
    require_local_jobs()
    target = targets.get_target(target_id)
    if target is None:
        raise HTTPException(404, "Target not found.")
    if target.get("kind") == "custom":
        if kind not in {"receptor", "ligand"}:
            raise HTTPException(404, "Target input not available.")
        custom = jobs.get_custom_target(target_id)
        if custom is None:
            raise HTTPException(404, "Target not found.")
        return PlainTextResponse(custom[kind])
    if target_id == targets.DEFAULT_TARGET and kind == "receptor":
        return FileResponse(ROOT / "static" / "3sxr.pdb", media_type="text/plain")
    filenames = {"receptor": "receptor.pdb", "ligand": "reference.sdf" if target_id == "aa2ar" else "crystal_ligand.mol2"}
    if target_id == targets.DEFAULT_TARGET or kind not in filenames:
        raise HTTPException(404, "Target input not available.")
    try:
        path = targets.benchmark_input(target_id, filenames[kind])
    except (OSError, ValueError) as exc:
        raise HTTPException(502, f"Could not load benchmark input: {exc}") from exc
    return FileResponse(path, media_type="text/plain")


@app.get("/api/targets/{target_id}/example-compounds")
def target_example_compounds(target_id: str) -> dict:
    require_local_jobs()
    if target_id == targets.DEFAULT_TARGET:
        return {"compounds": EXAMPLE, "source": "Bundled example compounds"}
    if targets.get_target(target_id) is None:
        raise HTTPException(404, "Target not found.")
    if target_id.startswith("custom-"):
        raise HTTPException(404, "Custom targets have no example compounds.")
    try:
        text = targets.benchmark_input(target_id, "actives_final.ism").read_text(encoding="utf-8")
    except (OSError, ValueError, UnicodeError) as exc:
        raise HTTPException(502, f"Could not load benchmark compounds: {exc}") from exc
    compounds = []
    for line in text.splitlines()[:4]:
        fields = line.split()
        if len(fields) < 2:
            raise HTTPException(502, "Benchmark compound list contains a malformed row.")
        name = fields[2] if len(fields) > 2 else f"DUD-E {fields[1]}"
        compounds.append(validate_docking_compound(Compound(name=name, smiles=fields[0])))
    if not compounds:
        raise HTTPException(502, "Benchmark compound list is empty.")
    return {"compounds": compounds, "source": f"DUD-E {target_id} actives; first four rows"}


@app.get("/api/projects")
def projects_list() -> list[dict]:
    require_local_jobs()
    return project_use_cases.list_projects(project_repository)


@app.post("/api/projects", status_code=201)
def projects_create(request: ProjectRequest) -> dict:
    require_local_jobs()
    name = request.name.strip()
    if not name or not name.isprintable():
        raise HTTPException(422, "A printable project name is required.")
    if targets.get_target(request.target_id) is None:
        raise HTTPException(422, "Select a known target.")
    try:
        return project_use_cases.create_project(project_repository, name, request.target_id)
    except LookupError as exc:
        raise HTTPException(422, "Select a known target.") from exc


@app.get("/api/projects/{project_id}")
def project_get(project_id: str) -> dict:
    require_local_jobs()
    project = project_use_cases.get_project(project_repository, project_id)
    if project is None:
        raise HTTPException(404, "Project not found.")
    return project


@app.put("/api/projects/{project_id}/compounds")
def project_save_compounds(project_id: str, request: ProjectCompounds) -> dict:
    require_local_jobs()
    compounds = [compound.model_dump() for compound in request.compounds]
    if not project_use_cases.save_project_compounds(project_repository, project_id, compounds):
        raise HTTPException(404, "Project not found.")
    return {"saved": True}


@app.get("/api/projects/{project_id}/jobs")
def project_jobs(project_id: str) -> list[dict]:
    require_local_jobs()
    if project_use_cases.get_project(project_repository, project_id) is None:
        raise HTTPException(404, "Project not found.")
    return docking_use_cases.list_docking_jobs(docking_repository, project_id)


def validate_docking_compound(compound: Compound) -> dict:
    name = compound.name.strip()
    smiles = compound.smiles.strip()
    mol = Chem.MolFromSmiles(smiles)
    if not name or not name.isprintable() or mol is None:
        raise HTTPException(422, f"Compound {name or '(unnamed)'}: a printable name and valid SMILES are required.")
    return {"name": name, "smiles": smiles}


@app.post("/api/projects/{project_id}/docking/jobs", status_code=202)
def submit_docking_batch(project_id: str, request: DockingBatch) -> dict:
    require_local_jobs()
    compounds = [validate_docking_compound(compound) for compound in request.compounds]
    try:
        batch_id, job_ids = docking_use_cases.submit_docking_batch(
            docking_repository, project_id, compounds
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except jobs.DailyJobLimitExceeded as exc:
        raise HTTPException(429, str(exc)) from exc
    except jobs.StorageLimitExceeded as exc:
        raise HTTPException(507, str(exc)) from exc
    return {"batch_id": batch_id, "job_ids": job_ids, "status": "queued"}


@app.post("/api/docking/jobs", status_code=202)
def submit_docking(request: DockingRequest) -> dict:
    require_local_jobs()
    compound = validate_docking_compound(request.compound)
    try:
        job_id = docking_use_cases.submit_docking(
            docking_repository, compound["name"], compound["smiles"]
        )
    except jobs.DailyJobLimitExceeded as exc:
        raise HTTPException(429, str(exc)) from exc
    except jobs.StorageLimitExceeded as exc:
        raise HTTPException(507, str(exc)) from exc
    return {"id": job_id, "status": "queued"}


@app.get("/api/docking/jobs/{job_id}")
def docking_job(job_id: str) -> dict:
    require_local_jobs()
    job = docking_use_cases.get_docking_job(docking_repository, job_id)
    if job is None:
        raise HTTPException(404, "Job not found.")
    return job


@app.get("/api/docking/jobs/{job_id}/receptor")
def docking_job_receptor(job_id: str) -> FileResponse:
    require_local_jobs()
    job = docking_use_cases.get_docking_job(docking_repository, job_id)
    if job is None:
        raise HTTPException(404, "Job not found.")
    if job["target_id"] == targets.DEFAULT_TARGET:
        return FileResponse(ROOT / "static" / "3sxr.pdb", media_type="text/plain")
    if len(job_id) != 32 or any(ch not in "0123456789abcdef" for ch in job_id):
        raise HTTPException(404, "Job receptor not available.")
    custom = jobs.get_custom_target(job["target_id"]) if job["target_id"].startswith("custom-") else None
    receptor_format = custom["receptor_format"] if custom is not None else "pdb"
    path = jobs.data_dir() / "jobs" / job_id / f"source-receptor.{receptor_format}"
    if not path.is_file():
        raise HTTPException(404, "Job receptor not available.")
    return FileResponse(path, media_type="text/plain")


@app.post("/api/analysis")
def analyze(request: AnalysisRequest) -> dict:
    if request.include_admet and len(request.compounds) > admet.MAX_COMPOUNDS:
        raise HTTPException(422, f"ADMET supports at most {admet.MAX_COMPOUNDS} compounds per calculation.")
    if request.target_id.startswith("custom-"):
        require_local_jobs()
    target = targets.get_target(request.target_id)
    if target is None:
        raise HTTPException(422, "Select a known target.")
    molecules = []
    for index, compound in enumerate(request.compounds, start=1):
        if not compound.name.strip() or not compound.smiles.strip():
            raise HTTPException(422, f"Compound {index}: name and SMILES are required.")
        mol = Chem.MolFromSmiles(compound.smiles.strip())
        if mol is None:
            raise HTTPException(422, f"Compound {index} ({compound.name}): invalid SMILES.")
        if mol.GetNumAtoms() > 150:
            raise HTTPException(422, f"Compound {index}: maximum 150 atoms.")
        molecules.append(mol)

    descriptors = DescriptorCalculator.calculate_descriptors(molecules)
    if len(descriptors) != len(molecules):
        raise RuntimeError("ChemDiscoveryML returned an unexpected number of descriptors.")
    admet_endpoints = None
    predictions = None
    if request.include_admet:
        try:
            admet_endpoints, predictions = admet.predict([compound.smiles.strip() for compound in request.compounds])
        except HTTPException:
            raise
        except Exception as exc:
            logging.getLogger(__name__).exception("ADMET prediction failed")
            raise HTTPException(503, "ADMET prediction failed. Please try again later.") from exc

    generator = AllChem.GetMorganGenerator(radius=2, fpSize=2048)
    reference = generator.GetFingerprint(molecules[0]) if request.similarity else None
    results = []
    for index, (compound, mol) in enumerate(zip(request.compounds, molecules)):
        props = calculate_drug_properties(compound.smiles.strip())
        drawing = Draw.MolDraw2DSVG(320, 200)
        drawing.DrawMolecule(mol)
        drawing.FinishDrawing()
        svg = base64.b64encode(drawing.GetDrawingText().encode()).decode()
        result = {
            "name": compound.name.strip(),
            "smiles": compound.smiles.strip(),
            "canonical_smiles": Chem.MolToSmiles(mol),
            "molecular_weight": round(props.molecular_weight, 2),
            "logp": round(props.logp, 2),
            "hbd": props.hbd,
            "hba": props.hba,
            "tpsa": round(props.tpsa, 2),
            "rotatable_bonds": props.rotatable_bonds,
            "lipinski_violations": props.lipinski_violations,
            "passes_lipinski": props.passes_lipinski,
            "structure_svg_base64": svg,
            "chemdiscovery_descriptors": {
                "molecular_formula": str(descriptors.iloc[index]["MolFormula"]),
                "heavy_atoms": int(descriptors.iloc[index]["NumHeavyAtoms"]),
                "ring_count": int(descriptors.iloc[index]["RingCount"]),
                "aromatic_rings": int(descriptors.iloc[index]["AromaticRings"]),
                "saturated_rings": int(descriptors.iloc[index]["NumSaturatedRings"]),
                "fraction_csp3": float(descriptors.iloc[index]["FractionCsp3"]),
                "bertz_complexity": float(descriptors.iloc[index]["BertzCT"]),
            },
        }
        if predictions is not None:
            result["admet_predictions"] = predictions[index]
        if reference is not None:
            result["similarity_to_first"] = round(
                DataStructs.TanimotoSimilarity(reference, generator.GetFingerprint(mol)), 3
            )
        results.append(result)

    result = {
        "status": "completed",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "target": (
            f"{target['name']} (reference only; no docking performed)"
            if target.get("kind") == "custom"
            else f"{target['name']}, PDB {target['pdb']} (reference only; no docking performed)"
        ),
        "settings": {
            "descriptors": "RDKit / MolecularDockingKit",
            "lipinski_pass": "at most one violation",
            "similarity": "Morgan radius 2, 2048 bits; Tanimoto to first compound"
            if request.similarity else None,
        },
        "versions": {
            "rdkit": rdBase.rdkitVersion,
            "MolecularDockingKit": version("MolecularDockingKit"),
            "MolecularDockingKit_required_revision": "8d423b6647e3bd3a65bc7ba4f6bb4c59a7ea3c23",
            "ChemDiscoveryML": version("ChemDiscoveryML"),
            "ChemDiscoveryML_required_revision": "c5ebbefb54f120fad822e084eaca9e89ffad9c2d",
            "app": app.version,
        },
        "limitations": [
            "Descriptors and similarity are not docking scores or biological activity predictions.",
            "The experimental reference structure is not a docked pose for these compounds.",
            "No docking calculation is run.",
        ],
        "results": results,
    }
    if admet_endpoints is not None:
        result["admet"] = {
            "model": "ADMET-AI",
            "version": version("admet-ai"),
            "endpoints": admet_endpoints,
        }
        result["limitations"].append(
            "ADMET-AI predictions are research estimates, not measured properties, clinical conclusions, "
            "or target-specific binding predictions. Classification outputs are model scores."
        )
    else:
        result["limitations"].append("No predictive ADMET model is run.")
    if auth.account_mode():
        jobs.save_comparison(result)
    return result
