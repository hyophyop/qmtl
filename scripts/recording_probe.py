"""Private cost worker. Import the runtime and the kernel from the chosen checkout."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from qmtl_runtime import dispatch
from qmtl_runtime.kernel import Kernel
from scripts import action_cases, action_trial
from scripts.latency_io import kernel_path


class Counter:
    """Count actual bytes, including delimiters. Only used outside the timing runs."""

    def __init__(self, pipe):
        self.pipe = pipe
        self.size = 0
        self.calls = 0

    def __getattr__(self, name):
        return getattr(self.pipe, name)

    def write(self, data):
        count = self.pipe.write(data)
        if count:
            self._record(bytes(data[:count]))
        return count

    def _record(self, data):
        # Raw nonblocking transfers may split a message across calls.
        self.size += len(data)
        self.calls += data.count(b"\n")

    def read(self, limit):
        data = self.pipe.read(limit)
        if data:
            self._record(data)
        return data

    def readline(self, limit):
        data = self.pipe.readline(limit)
        self._record(data)
        return data


def transferred(path, trial, expected):
    # Meter only applying the episode. Full replay on reopen and duplicate
    # checks are separate from the continuous sequence of events.
    frames, payloads = expected
    with (
        TemporaryDirectory() as folder,
        dispatch.Journal(Path(folder) / "journal", path, trial.config, create=True) as owner,
    ):
        child = owner._kernel._process
        child.stdin = sent = Counter(child.stdin)
        child.stdout = received = Counter(child.stdout)
        measurements = []
        for (key, event), frame in zip(trial.events, frames, strict=True):
            actual = owner.apply(key, event)
            if actual.duplicate or actual.frame != frame or actual.outbound != payloads.get(key):
                raise ValueError(f"{trial.name}/{key}: measured outcome changed")
            if sent.calls != received.calls:
                raise ValueError(f"{trial.name}/{key}: incomplete exchange")
            measurements.append([key, sent.calls, sent.size, received.size])
        return measurements


def wire_volumes(path):
    with Kernel(path) as kernel:
        result = {}
        for name in action_cases.DATA["paths"]:
            trial = action_cases.episode(name)
            expected = action_trial.prepare(kernel, trial)
            result[name] = transferred(path, trial, expected)
        return result


def main():
    source = Path(dispatch.__file__).resolve().parent
    if source != Path.cwd() / "python/qmtl_runtime":
        raise ValueError("wrong account owner")
    path = kernel_path()
    for message in sys.stdin:
        cmd = message.strip()
        if cmd == "volume":
            value = wire_volumes(path)
        elif cmd == "time":
            value = dict(load=list(os.getloadavg()), timing=action_trial.collect(path, 1))
        else:
            raise ValueError("unrecognized trial")
        print(json.dumps(value, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
