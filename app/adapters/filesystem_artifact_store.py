from pathlib import Path

from app import jobs


class FilesystemArtifactStore:
    def run_directory(self, workflow: str, run_id: str) -> Path:
        return jobs.data_dir() / f"{workflow}-runs" / run_id

    def write_text(self, workflow: str, run_id: str, relative_path: str, text: str) -> Path:
        path = self.run_directory(workflow, run_id) / relative_path
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def read_text(self, workflow: str, run_id: str, relative_path: str) -> str:
        return (self.run_directory(workflow, run_id) / relative_path).read_text(encoding="utf-8")

    def write_bytes(self, workflow: str, run_id: str, relative_path: str, data: bytes) -> Path:
        path = self.run_directory(workflow, run_id) / relative_path
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def read_bytes(self, workflow: str, run_id: str, relative_path: str) -> bytes:
        return (self.run_directory(workflow, run_id) / relative_path).read_bytes()
