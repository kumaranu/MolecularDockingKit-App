from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from app.adapters.calculator_executor import ASECalculatorExecutor
from app.adapters.docking_executor import RDockDockingExecutor
from app.adapters.fep_executor import OpenFEFEPExecutor
from app.adapters.filesystem_calculator_artifacts import FilesystemCalculatorArtifactStore
from app.adapters.filesystem_docking_artifacts import FilesystemDockingArtifactStore
from app.adapters.filesystem_fep_artifacts import FilesystemFEPArtifactStore
from app.adapters.filesystem_md_artifacts import FilesystemMDArtifactStore
from app.adapters.filesystem_mep_artifacts import FilesystemMEPArtifactStore
from app.adapters.md_executor import ASEMDExecutor
from app.adapters.mep_executor import ASEMEPExecutor
from app.adapters.sqlite_calculator_repository import SQLiteCalculatorRepository
from app.adapters.sqlite_docking_repository import SQLiteDockingRepository
from app.adapters.sqlite_fep_repository import SQLiteFEPRepository
from app.adapters.sqlite_md_repository import SQLiteMDRepository
from app.adapters.sqlite_mep_repository import SQLiteMEPRepository
from app.adapters.sqlite_project_repository import SQLiteProjectRepository
from app.adapters.sqlite_target_repository import SQLiteTargetRepository
from app.adapters.subprocess_execution import SubprocessExecutionAdapter
from app.adapters.molecular_analysis import RDKitMolecularAnalysisService
from app.adapters.local_deployment import LocalDeploymentAdapter

if TYPE_CHECKING:
    from app.use_cases.run_coordinator import RunCoordinator


@dataclass(frozen=True)
class ApplicationComposition:
    mep_repository: SQLiteMEPRepository
    mep_artifacts: FilesystemMEPArtifactStore
    mep_executor: ASEMEPExecutor
    calculator_repository: SQLiteCalculatorRepository
    calculator_artifacts: FilesystemCalculatorArtifactStore
    calculator_executor: ASECalculatorExecutor
    md_repository: SQLiteMDRepository
    md_artifacts: FilesystemMDArtifactStore
    md_executor: ASEMDExecutor
    docking_repository: SQLiteDockingRepository
    docking_artifacts: FilesystemDockingArtifactStore
    docking_executor: RDockDockingExecutor
    fep_repository: SQLiteFEPRepository
    fep_artifacts: FilesystemFEPArtifactStore
    fep_executor: OpenFEFEPExecutor
    project_repository: SQLiteProjectRepository
    target_repository: SQLiteTargetRepository
    molecular_analysis: RDKitMolecularAnalysisService
    subprocess_executor: SubprocessExecutionAdapter
    deployment: LocalDeploymentAdapter
    run_coordinator: "RunCoordinator | None" = None


def create_application_composition() -> ApplicationComposition:
    root = Path(__file__).resolve().parent.parent
    mep_repository = SQLiteMEPRepository()
    calculator_repository = SQLiteCalculatorRepository()
    md_repository = SQLiteMDRepository()
    docking_repository = SQLiteDockingRepository()
    fep_repository = SQLiteFEPRepository()
    project_repository = SQLiteProjectRepository()
    target_repository = SQLiteTargetRepository()
    molecular_analysis = RDKitMolecularAnalysisService()
    from app.use_cases.run_coordinator import RunCoordinator
    composition = ApplicationComposition(
        mep_repository=mep_repository,
        mep_artifacts=FilesystemMEPArtifactStore(),
        mep_executor=ASEMEPExecutor(),
        calculator_repository=calculator_repository,
        calculator_artifacts=FilesystemCalculatorArtifactStore(),
        calculator_executor=ASECalculatorExecutor(),
        md_repository=md_repository,
        md_artifacts=FilesystemMDArtifactStore(),
        md_executor=ASEMDExecutor(),
        docking_repository=docking_repository,
        docking_artifacts=FilesystemDockingArtifactStore(),
        docking_executor=RDockDockingExecutor(),
        fep_repository=fep_repository,
        fep_artifacts=FilesystemFEPArtifactStore(),
        fep_executor=OpenFEFEPExecutor(),
        project_repository=project_repository,
        target_repository=target_repository,
        molecular_analysis=molecular_analysis,
        subprocess_executor=SubprocessExecutionAdapter(),
        deployment=LocalDeploymentAdapter(root),
        run_coordinator=None,
    )
    object.__setattr__(composition, "run_coordinator", RunCoordinator(composition))
    return composition
