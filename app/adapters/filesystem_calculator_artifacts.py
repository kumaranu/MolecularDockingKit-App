from pathlib import Path

from app import jobs


class FilesystemCalculatorArtifactStore:
    def run_directory(self, run_id: str) -> Path:
        return jobs.data_dir() / "calculator-runs" / run_id

    def result_json(self, run_id: str) -> Path:
        return self.run_directory(run_id) / "output" / "metadata.json"

    def error_log(self, run_id: str) -> Path:
        return self.run_directory(run_id) / "error.log"
