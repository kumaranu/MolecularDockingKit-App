from app.deployment import DeploymentSettings
from app.ports import DeploymentPort


def deploy(port: DeploymentPort, settings: DeploymentSettings) -> None:
    port.deploy(settings)
