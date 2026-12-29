from pathlib import Path

from app.adapters.filesystem_artifact_store import FilesystemArtifactStore


class FilesystemFEPArtifactStore:
    def __init__(self) -> None:
        self.store = FilesystemArtifactStore()

    def task_directory(self, task_id: str) -> Path:
        return self.store.run_directory("fep", task_id)
