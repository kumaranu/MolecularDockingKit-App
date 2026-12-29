from pathlib import Path

from app import jobs


class FilesystemDockingArtifactStore:
    def run_directory(self, job_id: str) -> Path:
        return jobs.data_dir() / "jobs" / job_id

    def pose_sdf(self, job_id: str) -> Path:
        return self.run_directory(job_id) / "pose.sd"

    def receptor_mol2(self, job_id: str) -> Path:
        return self.run_directory(job_id) / "receptor.mol2"
