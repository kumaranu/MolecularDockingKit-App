class ASEMDExecutor:
    def execute(self, run: dict) -> dict:
        from app import worker
        return worker.execute_md(run)
