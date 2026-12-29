from pathlib import Path

from app import jobs


class FilesystemFEPArtifactStore:
    def task_directory(self, task_id: str) -> Path:
        return jobs.data_dir() / "fep-runs" / task_id
