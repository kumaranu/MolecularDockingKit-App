from fastapi import APIRouter, HTTPException

from app import targets
from app.config import RuntimeSettings
from app.presentation.schemas import ProjectCompounds, ProjectRequest
from app.use_cases import docking as docking_use_cases
from app.use_cases import projects as project_use_cases


def configure_project_routes(
    router: APIRouter,
    root,
    project_repository,
    docking_repository,
) -> None:
    def require_local_jobs() -> None:
        if not RuntimeSettings.from_environment(root).enable_local_jobs:
            raise HTTPException(503, "Local docking is disabled. See the README for setup.")

    @router.get("/projects")
    def projects_list() -> list[dict]:
        require_local_jobs()
        return project_use_cases.list_projects(project_repository)

    @router.post("/projects", status_code=201)
    def projects_create(request: ProjectRequest) -> dict:
        require_local_jobs()
        name = request.name.strip()
        if not name or not name.isprintable():
            raise HTTPException(422, "A printable project name is required.")
        if targets.get_target(request.target_id) is None:
            raise HTTPException(422, "Select a known target.")
        try:
            return project_use_cases.create_project(
                project_repository, name, request.target_id
            )
        except LookupError as exc:
            raise HTTPException(422, "Select a known target.") from exc

    @router.get("/projects/{project_id}")
    def project_get(project_id: str) -> dict:
        require_local_jobs()
        project = project_use_cases.get_project(project_repository, project_id)
        if project is None:
            raise HTTPException(404, "Project not found.")
        return project

    @router.put("/projects/{project_id}/compounds")
    def project_save_compounds(
        project_id: str, request: ProjectCompounds
    ) -> dict:
        require_local_jobs()
        compounds = [compound.model_dump() for compound in request.compounds]
        if not project_use_cases.save_project_compounds(
            project_repository, project_id, compounds
        ):
            raise HTTPException(404, "Project not found.")
        return {"saved": True}

    @router.get("/projects/{project_id}/jobs")
    def project_jobs(project_id: str) -> list[dict]:
        require_local_jobs()
        if project_use_cases.get_project(project_repository, project_id) is None:
            raise HTTPException(404, "Project not found.")
        return docking_use_cases.list_docking_jobs(
            docking_repository, project_id
        )
