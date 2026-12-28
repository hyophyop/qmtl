"""Time isolated reads of the same invalid declarations on an installed client."""

import json
import os
import platform
import shutil
import subprocess
import tempfile
from pathlib import Path

from .build_research_wheel import build
from .composition_cases import invalid_declaration
from .event_checks import store
from .sdk_conformance import FIXTURES, ROOT, emit, install_python, now


def compare(folder):
    wheel = build(folder / "artifacts", client_only=True)
    client = install_python(folder, wheel)
    python = [client.tools / "python", "-I"]
    batch = shutil.copy2(ROOT / "scripts/installed_portable.py", folder)
    example = shutil.copy2(ROOT / "examples/python/event_rules.py", folder)
    case = json.loads((FIXTURES / "composition.json").read_bytes())
    expected = case["expected"]["invalid_at"]
    paths = [
        store(folder, f"invalid{i}", invalid_declaration(case["input"], i))
        for i in range(len(expected))
    ]
    commands = {
        "individual": [[example, "-", "read", p, "-", "-"] for p in paths],
        "batch": [[batch, "reject", *paths]],
    }
    samples = {key: [] for key in commands}
    sizes = {}
    with tempfile.TemporaryFile() as log:
        for i in range(-2, 16):
            for label in reversed(commands) if i % 2 else commands:
                start = now()
                outputs = [
                    subprocess.check_output(
                        [*python, *args], cwd=folder, env=client.env, timeout=20
                    )
                    for args in commands[label]
                ]
                if label == "batch":
                    actual = json.loads(outputs[0])
                else:
                    actual = [[v["error"], v["port"]] for v in map(json.loads, outputs)]
                assert actual == expected
                log.write(json.dumps([i, actual]).encode() + b"\n")
                log.flush()
                elapsed = now() - start
                size = sum(map(len, outputs))
                assert sizes.setdefault(label, size) == size
                if i >= 0:
                    samples[label].append(elapsed)
    emit(
        system=platform.system(),
        cpu=platform.machine(),
        version=platform.python_version(),
        load=os.getloadavg(),
        wheel=wheel.stat().st_size,
        cases=len(paths),
        input_bytes=sum(p.stat().st_size for p in paths),
        stdout_bytes=sizes,
        samples_ns=samples,
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Keep assertions enabled.")
    with tempfile.TemporaryDirectory() as tmp:
        compare(Path(tmp).resolve())
