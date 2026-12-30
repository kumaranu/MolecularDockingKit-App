from __future__ import annotations

from app.domain import RunStatus, WorkflowKind


class RunCoordinator:
    def __init__(self, composition) -> None:
        self.composition = composition

    def list_runs(self, workflow: WorkflowKind, project_id: str) -> list[dict]:
        if workflow == WorkflowKind.DOCKING:
            return self.composition.docking_repository.list(project_id)
        if workflow == WorkflowKind.MEP:
            return self.composition.mep_repository.list(project_id)
        if workflow == WorkflowKind.MD:
            return self.composition.md_repository.list(project_id)
        if workflow == WorkflowKind.CALCULATOR:
            return self.composition.calculator_repository.list(project_id)
        if workflow == WorkflowKind.FEP:
            return self.composition.fep_repository.list(project_id)
        raise ValueError(f"Unsupported workflow: {workflow}")

    def get_run(self, workflow: WorkflowKind, run_id: str) -> dict | None:
        if workflow == WorkflowKind.DOCKING:
            return self.composition.docking_repository.get(run_id)
        if workflow == WorkflowKind.MEP:
            return self.composition.mep_repository.get(run_id)
        if workflow == WorkflowKind.MD:
            return self.composition.md_repository.get(run_id)
        if workflow == WorkflowKind.CALCULATOR:
            return self.composition.calculator_repository.get(run_id)
        if workflow == WorkflowKind.FEP:
            return self.composition.fep_repository.get(run_id)
        raise ValueError(f"Unsupported workflow: {workflow}")

    def normalize_status(self, run: dict) -> RunStatus:
        try:
            return RunStatus(run["status"])
        except (KeyError, ValueError) as exc:
            raise ValueError("Run has an invalid status.") from exc
