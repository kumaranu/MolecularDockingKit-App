import os
from pathlib import Path
import subprocess
import textwrap

import pytest


WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/deploy-oracle.yml"


@pytest.fixture
def configure_ssh_script():
    workflow = WORKFLOW.read_text()
    step = workflow.split("      - name: Configure SSH\n", 1)[1]
    script = step.split("        run: |\n", 1)[1].split("\n      - name:", 1)[0]
    return textwrap.dedent(script)


@pytest.fixture
def private_key(tmp_path):
    key_path = tmp_path / "test_key"
    subprocess.run(
        ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key_path)],
        check=True,
    )
    return key_path.read_text()


@pytest.mark.parametrize("line_endings", ["unix", "windows", "no_final_newline"])
def test_configure_ssh_accepts_private_key(
    tmp_path, configure_ssh_script, private_key, line_endings
):
    if line_endings == "windows":
        private_key = private_key.replace("\n", "\r\n")
    elif line_endings == "no_final_newline":
        private_key = private_key.rstrip("\n")

    env = {
        **os.environ,
        "HOME": str(tmp_path),
        "ORACLE_SSH_KEY": private_key,
        "ORACLE_KNOWN_HOSTS": "example ssh-ed25519 example",
        "ORACLE_HOST": "example",
        "ORACLE_USER": "example",
    }
    result = subprocess.run(
        ["bash", "-e", "-c", configure_ssh_script], env=env, capture_output=True
    )
    assert result.returncode == 0, result.stderr.decode()


def test_configure_ssh_rejects_invalid_private_key(tmp_path, configure_ssh_script):
    env = {
        **os.environ,
        "HOME": str(tmp_path),
        "ORACLE_SSH_KEY": "not-a-private-key",
        "ORACLE_KNOWN_HOSTS": "example ssh-ed25519 example",
        "ORACLE_HOST": "example",
        "ORACLE_USER": "example",
    }
    result = subprocess.run(
        ["bash", "-e", "-c", configure_ssh_script], env=env, capture_output=True
    )
    assert result.returncode != 0
    assert b"complete, unencrypted" in result.stdout
    assert b"not-a-private-key" not in result.stdout + result.stderr
