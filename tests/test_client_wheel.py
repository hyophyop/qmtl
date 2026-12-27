"""The portable SDK must load directly from the wheel, before runtime packaging."""

import subprocess
import sys

from scripts.build_research_wheel import build


def test_portable_sdk_imports_without_checkout_or_server(tmp_path):
    wheel = build(tmp_path, client_only=True)
    subprocess.run(
        [
            sys.executable,
            "-I",
            "-S",
            "-c",
            """
import importlib.util
import sys
sys.path.insert(0, sys.argv[1])
from qmtl import AsyncSession, Quotes, Session, explain
assert explain(Quotes("X", 5, 12, 2, 1))["history"] == 60
for module in ("trace_comparison", "recording", "gateway", "owner"):
    assert importlib.util.find_spec("qmtl_runtime." + module) is None, module
""",
            str(wheel),
        ],
        cwd=tmp_path,
        timeout=15,
        check=True,
    )
