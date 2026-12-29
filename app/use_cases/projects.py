from __future__ import annotations

from app.ports import ProjectRepository


def list_projects(repository: ProjectRepository) -> list[dict]:
    return repository.list()


def create_project(repository: ProjectRepository, name: str, target_id: str) -> dict:
    return repository.create(name, target_id)


def get_project(repository: ProjectRepository, project_id: str) -> dict | None:
    return repository.get(project_id)


def save_project_compounds(repository: ProjectRepository, project_id: str, compounds: list[dict]) -> bool:
    return repository.save_compounds(project_id, compounds)
