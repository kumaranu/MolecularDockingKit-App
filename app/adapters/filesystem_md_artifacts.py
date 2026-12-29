from pathlib import Path

from app import jobs


class FilesystemMDArtifactStore:
    def run_directory(self, run_id: str) -> Path:
        return jobs.data_dir() / "md-runs" / run_id

    def trajectory_sdf(self, run_id: str) -> Path:
        return self.run_directory(run_id) / "trajectory.sdf"

    def final_sdf(self, run_id: str) -> Path:
        return self.run_directory(run_id) / "final.sdf"

    def energies_csv(self, run_id: str) -> Path:
        return self.run_directory(run_id) / "energies.csv"
