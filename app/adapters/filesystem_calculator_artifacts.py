from pathlib import Path

from app.adapters.filesystem_artifact_store import FilesystemArtifactStore


class FilesystemCalculatorArtifactStore:
    def __init__(self) -> None:
        self.store = FilesystemArtifactStore()

    def run_directory(self, run_id: str) -> Path:
        return self.store.run_directory("calculator", run_id)

    def result_json(self, run_id: str) -> Path:
        return self.run_directory(run_id) / "output" / "metadata.json"

    def error_log(self, run_id: str) -> Path:
        return self.run_directory(run_id) / "error.log"
