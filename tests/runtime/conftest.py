import json
import os
from pathlib import Path

import pytest


@pytest.fixture(scope="session")
def kernel_path():
    return Path(os.environ["QMTL_KERNEL"])


@pytest.fixture(scope="session")
def examples():
    def load(name):
        return json.loads(Path(f"contracts/fixtures/{name}.json").read_text())

    return load("data_dag"), load("first_run")
