class RDockDockingExecutor:
    def execute(self, job: dict) -> dict:
        from app.executors.docking import execute_docking

        return execute_docking(job)
