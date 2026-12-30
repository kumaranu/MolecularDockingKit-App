from fastapi import APIRouter


def workflow_router() -> APIRouter:
    return APIRouter(prefix="/api")


def workflow_routers() -> dict[str, APIRouter]:
    return {
        "docking": workflow_router(),
        "mep": workflow_router(),
        "md": workflow_router(),
        "calculator": workflow_router(),
        "fep": workflow_router(),
        "projects": workflow_router(),
        "targets": workflow_router(),
        "analysis": workflow_router(),
    }
