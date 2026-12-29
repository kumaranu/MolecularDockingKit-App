from __future__ import annotations

from app import jobs


class SQLiteProjectRepository:
    def list(self) -> list[dict]:
        return jobs.list_projects()

    def create(self, name: str, target_id: str) -> dict:
        return jobs.create_project(name, target_id)

    def get(self, project_id: str) -> dict | None:
        return jobs.get_project(project_id)

    def save_compounds(self, project_id: str, compounds: list[dict]) -> bool:
        return jobs.save_compounds(project_id, compounds)
