"""Single-process probe. Each checkout supplies its own Journal, kernel and sinks."""

from __future__ import annotations

import json
import os
import platform
import sqlite3
import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns as clock
from time import sleep

from qmtl_runtime import dispatch
from qmtl_runtime.artifact import artifact
from qmtl_runtime.dispatch import Authority, Journal
from qmtl_runtime.kernel import Kernel
from ready_meter import recording

from scripts.action_cases import DATA, episode
from scripts.action_trial import boundary, prepare
from scripts.build_identity import compiler_metadata
from scripts.dispatch_trial import same
from scripts.latency_io import digest, kernel_path


def schedule(trial, spec, load):
    if load == "original":
        return [(n, n + 1, None) for n in range(len(trial.events))]
    keys = [k for k, _ in trial.events]
    waves = []
    due = 0
    for start, last in spec["paths"][trial.name]:
        if start in spec["triggers"]:
            due += spec["spacing_us"][load] * 1000
        waves.append((keys.index(start), keys.index(last) + 1, due))
    return waves


def offer(journal, events, group):
    if group:
        return journal.apply_ready(events)
    return (journal.apply(*events[0]),)


def sample(path, spec, trial, sink, expected, load, group, detail, authority):
    frames, payloads = expected
    arrivals = schedule(trial, spec, load)
    start = clock()
    with (
        TemporaryDirectory() as directory,
        recording() if detail else nullcontext([]) as log,
        Journal(
            Path(directory) / "account", path, trial.config, create=True, location=authority
        ) as journal,
        boundary(Path(directory) / "destination", sink) as (write, receive),
    ):
        cuts = []
        observed = []
        flags = [
            journal._db.execute("pragma " + key).fetchone()[0]
            for key in ("journal_mode", "synchronous", "fullfsync")
        ]
        prepared = barrier = clock()
        for head, tail, delay in arrivals:
            available = max(prepared + delay, barrier) if delay is not None else None
            if available:
                while (pause := available - clock()) > 0:
                    sleep(pause / 1e9)
            while head < tail:
                log.clear()
                before = clock()
                response = offer(journal, trial.events[head:tail], group)
                recorded = clock()
                outgoing = response[-1].outbound
                if outgoing is not None:
                    write(outgoing[:1])
                    first = clock()
                    write(outgoing[1:])
                    last = barrier = clock()
                else:
                    first = last = None
                cuts.append(
                    [len(response), available or before, before, recorded, first, last, log.copy()]
                )
                for effect in response:
                    key = trial.events[head][0]
                    if head >= tail or effect.duplicate or effect.outbound != payloads.get(key):
                        raise ValueError(f"wrong response for {key}")
                    observed.append(effect.frame)
                    head += 1
        same(frames, observed)
        actual = receive()
        if actual != b"".join(payloads.values()):
            raise ValueError("recorded command bytes changed")
        same(frames, journal.read().frames)
        for key, event in trial.events:
            if key in payloads:
                repeated = journal.apply(key, event)
                if not repeated.duplicate or repeated.outbound is not None:
                    raise ValueError("repeated authorization")
        verified = clock()
    return dict(
        start=start,
        prepared=prepared,
        flags=flags,
        cuts=cuts,
        wire=digest(actual),
        verified=verified,
        load1=os.getloadavg()[0],
    )


def main():
    if (
        not __debug__
        or Path(dispatch.__file__).resolve().parent != Path.cwd() / "python/qmtl_runtime"
    ):
        raise ValueError("run from an unmodified checkout with assertions enabled")
    path = kernel_path()
    trials = {name: episode(name) for name in DATA["paths"]}
    with Kernel(path) as kernel:
        proofs = {k: prepare(kernel, v) for k, v in trials.items()}
    cases = {}
    for k, trial in trials.items():
        frames, commands = proofs[k]
        cases[k] = dict(
            events=trial.events,
            config=trial.config,
            frames=frames,
            bytes={e: len(v) for e, v in commands.items()},
        )
    spec = None
    for line in sys.stdin:
        request = json.loads(line)
        if isinstance(request, dict) and spec is None:
            spec = request
            result = dict(
                revision=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                artifact=artifact(path),
                python=platform.python_version(),
                platform=platform.platform(),
                sqlite=sqlite3.sqlite_version,
                kernel=digest(path.read_bytes()),
                cases=cases,
                **compiler_metadata(path),
            )
        else:
            name, sink, load, group, detail, sync = request
            result = sample(
                path, spec, trials[name], sink, proofs[name], load, group, detail, Authority(sync)
            )
        print(json.dumps(result, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
