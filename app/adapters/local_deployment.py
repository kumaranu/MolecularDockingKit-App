import os
import subprocess
from pathlib import Path

from app.deployment import DeploymentSettings


class LocalDeploymentAdapter:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.script = root / "scripts" / "deploy_to_oracle.sh"

    def deploy(self, settings: DeploymentSettings) -> None:
        environment = os.environ.copy()
        environment.update({
            "ORACLE_HOST": settings.host,
            "ORACLE_USER": settings.user,
            "ORACLE_SSH_KEY": settings.ssh_key,
            "ORACLE_APP_DIR": settings.app_dir,
            "ORACLE_PUBLIC_URL": settings.public_url,
        })
        subprocess.run(
            ["bash", str(self.script)],
            cwd=self.root,
            env=environment,
            check=True,
        )
