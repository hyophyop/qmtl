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
