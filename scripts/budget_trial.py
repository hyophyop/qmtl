"""Capacity reservations in two native processes joined by a local socket."""

from __future__ import annotations

import argparse
from collections import defaultdict
import gzip
import json
from pathlib import Path
import platform
import socket
import subprocess
from time import monotonic_ns

from .dispatch_cases import case
from .latency_io import digest, kernel_path, records, wire
from .latency_metrics import distribution

DATA, EXPECTED = case("delegation")


def schedule(runs):
    for i in range(runs):
        for row, (name, initial, requests) in enumerate(DATA["work"]):
            for first, _ in DATA["orders"]:
                order = DATA["modes"] if (i + first + row) % 2 == 0 else reversed(DATA["modes"])
                for mode in order:
                    yield (
                        row,
                        name,
                        first,
                        dict(
                            mode=mode,
                            limit=DATA["limit"],
                            scope=DATA["scope"],
                            initial=initial,
                            requests=requests,
                        ),
                    )


def execute(path: Path, runs: int):
    plan = b"".join(wire([bool(first), spec]) + b"\n" for _, _, first, spec in schedule(runs))
    begin = monotonic_ns()
    left, right = socket.socketpair()
    with (
        left,
        right,
        subprocess.Popen([path, "--budget", "owner", "+RTS", "-N1"], stdin=left, stdout=left) as owner,
    ):
        left.close()
        try:
            client = subprocess.run(
                [path, "--budget", "client", str(right.fileno()), "+RTS", "-N1"],
                input=plan,
                stdout=subprocess.PIPE,
                pass_fds=(right.fileno(),),
                check=True,
                timeout=60,
            )
            right.close()
            if owner.wait(timeout=10):
                raise RuntimeError("budget owner stopped early")
        finally:
            if owner.poll() is None:
                owner.kill()
                owner.wait(timeout=10)
    return dict(
        runs=runs,
        input_sha256=digest(plan),
        kernel=digest(path.read_bytes()),
        clocks="getMonotonicTimeNSec",
        elapsed_ns=monotonic_ns() - begin,
        platform=platform.platform(),
        revision=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        ghc=subprocess.check_output(["ghc", "--numeric-version"], text=True).strip(),
        samples=list(records(client.stdout)),
    )


def require(condition, where):
    if not condition:
        raise ValueError(where)


def verify(data):
    runs = data["runs"]
    scenarios = list(schedule(runs))
    require(
        data["input_sha256"]
        == digest(b"".join(wire([bool(f), s]) + b"\n" for _, _, f, s in scenarios)),
        "inputs",
    )
    timings = defaultdict(lambda: defaultdict(list))
    counts = defaultdict(lambda: defaultdict(int))
    previous = 0
    for i, ((row, name, first, spec), result) in enumerate(
        zip(scenarios, data["samples"], strict=True)
    ):
        mode = spec["mode"]
        where = f"{i}/{mode}/{name}/{first}"
        key = mode + "/" + name
        samples = timings[key]
        tally = counts[key]
        tally["trials"] += 1
        require(result["mode"] == mode, where + "/mode")
        clocks = result["clocks"]
        begin, prepared, closing, end = clocks
        require([previous, *clocks] == sorted([previous, *clocks]), where + "/clock")
        previous = end
        samples["setup"].append(prepared - begin)
        samples["return"].append(end - closing)
        samples["pair"].append(closing - prepared)
        scores = [0, 0]
        decisions = result["decisions"]
        order = DATA["orders"][first]
        require([int(d[0]) for d in decisions] == order, where + "/ordering")
        want = "central_reverse" if mode == "central" and first else mode
        for pos, (side, verdict, amount, start, finish, messages) in enumerate(decisions):
            j = int(side)
            require(prepared <= start <= finish <= closing, where + "/timing")
            offered = spec["requests"][j]
            required = EXPECTED[want][row][j]
            expected_code = "granted" if required else "insufficient_limit"
            require(amount == required and verdict == expected_code, where + "/outcome")
            scores[j] = amount
            samples["decision"].append(finish - start)
            samples[verdict].append(finish - start)
            tally[verdict] += 1
            should_extend = mode == "delegated" and offered > spec["initial"][j]
            expected_messages = 1 + pos if mode == "central" else int(should_extend)
            require(len(messages) == expected_messages, where + "/calls")
            if should_extend:
                tally["extensions"] += 1
                tally["additional_units"] += max(amount - spec["initial"][j], 0)
                tally["extension_success"] += int(amount > 0)
            last = start
            for k, (reason, version, charged, times) in enumerate(messages):
                a, sent, received, done, z = times
                require(
                    last <= a <= sent <= z <= finish and a <= received <= done <= z,
                    where + "/exchange_clock",
                )
                last = z
                stale = mode == "central" and pos == 1 and k == 0
                require(reason == ("reservation_conflict" if stale else verdict), where + "/retry")
                if mode == "central":
                    expected_hold = sum(scores) - (amount if stale else 0)
                    expected_version = 1 + int(pos == 1 and not stale and amount > 0)
                else:
                    expected_hold = sum(spec["initial"]) + max(0, amount - spec["initial"][j])
                    expected_version = 2 + int(amount > 0)
                require(charged == expected_hold and version == expected_version, where + "/charge")
                tally["conflicts"] += int(stale)
                tally["calls"] += 1
                samples["round_trip"].append(z - a)
                samples["write"].append(sent - a)
                samples["to_owner"].append(received - a)
                samples["queued_after_write"].append(max(0, received - sent))
                samples["application"].append(done - received)
                samples["reply"].append(z - done)
                if k:
                    samples["retry"].append(z - a)
                if should_extend:
                    samples["extension"].append(z - a)
        if mode == "central":
            first_reply = decisions[0][-1][0][-1][-1]
            second_send = decisions[1][-1][0][-1][1]
            require(second_send <= first_reply, where + "/serial_cut")
        if mode == "delegated":
            idle = result["charged"] - sum(scores)
            require(idle == EXPECTED["delegated_unused"][row], where + "/idle")
            tally["idle_units"] += idle
            require(
                sum(len(d[-1]) for d in decisions) == EXPECTED["delegated_extra_requests"][row],
                where + "/extra",
            )
        else:
            require(result["charged"] == 0, where + "/not_delegated")
        if mode != "independent":
            require(max(result["charged"], sum(scores)) <= DATA["limit"], where + "/overdraft")
        tally["locked_units"] += sum(scores)
    return {
        key: dict(
            counts=dict(counts[key]), distributions={k: distribution(v) for k, v in samples.items()}
        )
        for key, samples in timings.items()
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("path", type=Path)
    p.add_argument("--run", action="store_true")
    opts = p.parse_args()
    if opts.run:
        opts.path.mkdir(exist_ok=False, parents=True)
        raw = execute(kernel_path(), DATA["runs"])
        verify(raw)
        (opts.path / "raw.json.gz").write_bytes(gzip.compress(wire(raw), mtime=0))
    body = (opts.path / "raw.json.gz").read_bytes()
    archived = json.loads(gzip.decompress(body))
    require(archived["runs"] == DATA["runs"], "sample size")
    result = dict(sha256=digest(body), results=verify(archived))
    expected = opts.path / "observed.json"
    if opts.run:
        expected.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    require(result == json.loads(expected.read_bytes()), "summary")
    print("mode/case decisions p50 p99 locked calls idle conflicts return_p50")
    for key, cell in result["results"].items():
        d = cell["distributions"]
        c = cell["counts"]
        print(
            key,
            *(d["decision"][k] for k in ("n", "p50", "p99")),
            *(c.get(k, 0) for k in ("locked_units", "calls", "idle_units", "conflicts")),
            d["return"]["p50"],
        )


if __name__ == "__main__":
    main()
