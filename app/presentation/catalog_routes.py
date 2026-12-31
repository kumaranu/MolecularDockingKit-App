import importlib.util
import os
import shutil
from pathlib import Path

from fastapi import APIRouter

from app import admet, benchmark_cases, calculator_catalog
from app.config import RuntimeSettings
from app.presentation.api import api_status


def catalog_router(root: Path, example_compounds: list[dict]) -> APIRouter:
    router = APIRouter(prefix="/api")

    @router.get("/example")
    def example() -> dict:
        return {
            "target": "BMX kinase, PDB 3SXR",
            "target_url": "https://www.rcsb.org/structure/3SXR",
            "compounds": example_compounds,
        }

    @router.get("/docking")
    def docking_availability() -> dict:
        return {
            "enabled": os.environ.get("MDK_ENABLE_LOCAL_JOBS") == "1",
            "timeout_seconds": os.environ.get("MDK_JOB_TIMEOUT_SECONDS"),
            "cpu_seconds": os.environ.get("MDK_JOB_CPU_SECONDS"),
            "address_space_mb": os.environ.get("MDK_JOB_MAX_RSS_MB"),
            "output_mb": os.environ.get("MDK_JOB_MAX_OUTPUT_MB"),
            "account_storage_limit_bytes": os.environ.get("MDK_ACCOUNT_STORAGE_LIMIT_BYTES"),
        }

    @router.get("/md")
    def md_availability() -> dict:
        try:
            import ase_md_workflows  # noqa: F401
            available = True
        except ImportError:
            available = False
        return api_status(
            enabled=os.environ.get("MDK_ENABLE_LOCAL_JOBS") == "1" and available,
            available=available,
            limitations=[
                "Isolated-molecule vacuum MD only.",
                "No solvent, protein, periodic boundaries, or binding free energy.",
                "MMFF94 and default settings require scientific review.",
            ],
        )

    @router.get("/mep")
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
        if calculator_catalog.hosted_calculators():
            xtb_available = "xtb" in calculator_catalog.available_engine_ids()
        settings = RuntimeSettings.from_environment(root)
        default_model = settings.mace_model
        return {
            **api_status(
                enabled=os.environ.get("MDK_ENABLE_LOCAL_JOBS") == "1" and available,
                available=available,
                limitations=[
                    "Isolated-system NEB/CI-NEB only.",
                    "Endpoints are not optimized or vibrationally verified by this workflow.",
                    "Convergence is not proof of a transition state or validated reaction barrier.",
                ],
            ),
            "mace_available": mace_available,
            "default_mace_model_available": mace_available and default_model.is_file(),
            "xtb_available": xtb_available,
            "hosted_calculators": calculator_catalog.hosted_calculators(),
        }

    @router.get("/calculators")
    def calculator_availability() -> dict:
        available = importlib.util.find_spec("ase_calculator_workflows") is not None
        available_ids = set(calculator_catalog.available_engine_ids())

        catalog = [
            {
                "id": engine,
                "name": name,
                "schema": calculator_catalog.SCHEMAS.get(engine, {
                    "methods": ["PBE"],
                    "bases": ["none"],
                    "options": [],
                    "show_charge": True,
                    "show_multiplicity": True,
                    "show_nprocs": True,
                }),
            }
            for engine, name in calculator_catalog.CALCULATORS
        ]
        engines = [item for item in catalog if item["id"] in available_ids]
        all_engine_ids = {item["id"] for item in catalog}
        available_ids = {item["id"] for item in engines}
        experimental_enabled = (
            os.environ.get("MDK_ALLOW_EXPERIMENTAL_CALCULATORS") == "1"
            and not calculator_catalog.hosted_calculators()
        )
        experimental = [
            item for item in catalog
            if item["id"] not in available_ids
            and (experimental_enabled or item["id"] in all_engine_ids)
        ] if experimental_enabled else []
        return {
            "enabled": os.environ.get("MDK_ENABLE_LOCAL_JOBS") == "1" and available,
            "available": available,
            "hosted_calculators": calculator_catalog.hosted_calculators(),
            "engines": engines,
            "experimental_engines": experimental,
            "experimental_enabled": experimental_enabled,
            "limitations": [
                "Single-point energies only; these runs do not produce NEB forces.",
                "External engines require their own executables, licenses, models, bases, or environment.",
                "Results require convergence and scientific validation; package availability is not proof of an engine install.",
            ],
        }

    @router.get("/fep")
    def fep_availability() -> dict:
        available = importlib.util.find_spec("fep_workflows") is not None
        backend_available = shutil.which("openfe") is not None
        timeout_available = RuntimeSettings.from_environment(root).job_timeout_seconds is not None
        return {
            "enabled": (
                os.environ.get("MDK_ENABLE_LOCAL_JOBS") == "1"
                and os.environ.get("MDK_ENABLE_FEP") == "1"
                and available
                and backend_available
                and timeout_available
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

    @router.get("/admet")
    def admet_availability() -> dict:
        return admet.availability()

    @router.get("/benchmark-cases")
    def benchmark_case_catalog() -> list[dict[str, str]]:
        return benchmark_cases.list_cases()

    return router
