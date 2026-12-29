from pathlib import Path

from app.adapters.filesystem_artifact_store import FilesystemArtifactStore


class FilesystemMEPArtifactStore:
    def __init__(self) -> None:
        self.store = FilesystemArtifactStore()

    def run_directory(self, run_id: str) -> Path:
        return self.store.run_directory("mep", run_id)

    def path_xyz(self, run_id: str) -> Path:
        return self.run_directory(run_id) / "neb-output" / "path.xyz"

    def energies_csv(self, run_id: str) -> Path:
        return self.run_directory(run_id) / "neb-output" / "energies.csv"

    def metadata_json(self, run_id: str) -> Path:
        return self.run_directory(run_id) / "neb-output" / "metadata.json"

    def error_log(self, run_id: str) -> Path:
        run_directory = self.run_directory(run_id)
        direct = run_directory / "error.log"
        if direct.is_file():
            return direct
        return run_directory / "neb-output" / "error.log"
