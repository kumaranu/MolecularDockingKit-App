class ASECalculatorExecutor:
    def execute(self, run: dict) -> dict:
        from app.executors.calculator import execute_calculator

        return execute_calculator(run)
