from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any


class RunStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class WorkflowKind(str, Enum):
    DOCKING = "docking"
    MEP = "mep"
    MD = "md"
    CALCULATOR = "calculator"
    FEP = "fep"


@dataclass(frozen=True)
class RunOutcome:
    status: RunStatus
    result: dict[str, Any] | None = None
    error: str | None = None

    @classmethod
    def completed(cls, result: dict[str, Any] | None = None) -> "RunOutcome":
        return cls(status=RunStatus.COMPLETED, result=result)

    @classmethod
    def failed(cls, error: str, result: dict[str, Any] | None = None) -> "RunOutcome":
        return cls(status=RunStatus.FAILED, result=result, error=error)


def validate_run_outcome(outcome: RunOutcome) -> RunOutcome:
    if outcome.status == RunStatus.COMPLETED and outcome.error:
        raise ValueError("A completed run cannot contain an error.")
    if outcome.status == RunStatus.FAILED and not outcome.error:
        raise ValueError("A failed run requires an error.")
    if outcome.status not in {RunStatus.COMPLETED, RunStatus.FAILED}:
        raise ValueError("Only completed or failed outcomes can be persisted.")
    return outcome
