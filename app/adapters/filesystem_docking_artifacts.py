from pathlib import Path

from app.adapters.filesystem_artifact_store import FilesystemArtifactStore


class FilesystemDockingArtifactStore:
    def __init__(self) -> None:
        self.store = FilesystemArtifactStore()

    def run_directory(self, job_id: str) -> Path:
        return self.store.run_directory("job", job_id)

    def pose_sdf(self, job_id: str) -> Path:
        return self.run_directory(job_id) / "pose.sd"

    def receptor_mol2(self, job_id: str) -> Path:
        return self.run_directory(job_id) / "receptor.mol2"
