class ASEMDExecutor:
    def execute(self, run: dict) -> dict:
        from app.executors.md import execute_md

        return execute_md(run)
