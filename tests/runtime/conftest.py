import json
import os
import subprocess
from pathlib import Path

import pytest


@pytest.fixture(scope="session")
def kernel_path():
    if "QMTL_KERNEL" in os.environ:
        return Path(os.environ["QMTL_KERNEL"])
    subprocess.run(["cabal", "build", "exe:qmtl-kernel"], check=True)
    return Path(subprocess.check_output(["cabal", "list-bin", "exe:qmtl-kernel"], text=True).strip())


@pytest.fixture(scope="session")
def examples():
    def load(name):
        return json.loads(Path(f"contracts/fixtures/{name}.json").read_text())

    return load("data_dag"), load("first_run")


@pytest.fixture(scope="module")
def engine(kernel_path):
    from qmtl_runtime.kernel import Kernel

    with Kernel(kernel_path) as service:
        yield service


@pytest.fixture
def world(tmp_path, kernel_path):
    from qmtl import Session
    from qmtl_runtime.deployment import Deployment
    from qmtl_runtime.owner import profile
    from qmtl_runtime.transport import encode

    with Deployment(
        tmp_path / "project", kernel_path, mode="distributed", diagnostics=True
    ) as owner:
        path = tmp_path / "profile.json"
        path.write_bytes(encode(profile(owner.client(), owner.mode)))
        path.chmod(0o600)
        with Session.connect(path) as s:
            yield owner, s.world("paper")
