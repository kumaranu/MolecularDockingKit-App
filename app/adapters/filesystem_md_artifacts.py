from pathlib import Path

from app.adapters.filesystem_artifact_store import FilesystemArtifactStore


class FilesystemMDArtifactStore:
    def __init__(self) -> None:
        self.store = FilesystemArtifactStore()

    def run_directory(self, run_id: str) -> Path:
        return self.store.run_directory("md", run_id)

    def trajectory_sdf(self, run_id: str) -> Path:
        return self.run_directory(run_id) / "trajectory.sdf"

    def final_sdf(self, run_id: str) -> Path:
        return self.run_directory(run_id) / "final.sdf"

    def energies_csv(self, run_id: str) -> Path:
        return self.run_directory(run_id) / "energies.csv"
