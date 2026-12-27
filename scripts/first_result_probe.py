"""Measure projection, transport bytes and validation against frozen paper prefixes."""

import argparse
import json
import platform
import tempfile
from pathlib import Path
from time import perf_counter_ns

from qmtl import Recording, Session, read_strategy
from qmtl.session import Target
from qmtl.world import _run
from qmtl_runtime.authoring import summary
from qmtl_runtime.deployment import Deployment
from qmtl_runtime.transport import decode, encode

from .composition_probe import age_sample
from .first_result_cases import recordings, verify
from .latency_io import kernel_path
from .trace_comparison_probe import describe


def prepare(folder):
    with (
        tempfile.TemporaryDirectory() as tmp,
        Deployment(Path(tmp), kernel_path(), mode="pseudo-distributed") as owner,
        Session(Target(owner.client(), owner.mode), None, Path(tmp).resolve()) as session,
    ):
        world = session.world("paper")
        program, window, check = age_sample(512)
        short = (r for r in recordings() if r[0] in {"closed", "required"})
        for name, raw, tape in (*short, ("window", program, window)):
            run = world.submit(read_strategy(encode(raw)), data=Recording(tape), request_id=name)
            progress = run.result()
            if name == "window":
                check(progress["rows"])
                assert run.summary()["rows"] == 96
            else:
                verify(name, run.summary(), progress)
            (folder / (name + ".json")).write_bytes(
                encode(dict(receipt=run.receipt, progress=progress))
            )


def sample(packet, expected, log):
    start = perf_counter_ns()
    report = summary(**packet)
    sent = perf_counter_ns()
    wire = encode(dict(packet, summary=report))
    response = _run(None, decode(wire)).summary()
    assert response == expected
    record = encode(response)
    log.write(record + b"\n")
    log.flush()
    return sent - start, perf_counter_ns() - start, len(wire), len(record)


def measure(path, pairs):
    packet = decode(path.read_bytes())
    expected = summary(**packet)
    if path.stem != "window" and "valid_decisions" in expected:
        verify(path.stem, expected, packet["progress"])
    with tempfile.TemporaryFile() as log:
        for _ in range(32):
            sample(packet, expected, log)
        return [sample(packet, expected, log) for _ in range(pairs)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("mode", choices=["prepare", "measure", "report"])
    parser.add_argument("--pairs", type=int, default=512)
    args = parser.parse_args()
    if not __debug__ or args.pairs < 1:
        parser.error("Enable assertions and use positive pair counts.")
    folder = args.folder
    if args.mode == "prepare":
        prepare(folder)
        return
    if args.mode == "measure":
        print(json.dumps({p.stem: measure(p, args.pairs) for p in sorted(folder.glob("*.json"))}))
        return
    for arm in ("before", "after"):
        batches = [json.loads((folder / f"{arm}-{i}").read_bytes()) for i in range(1, 5)]
        assert set(batches[0]) == {"closed", "required", "window"}
        for name in batches[0]:
            observations = [row for b in batches for row in b[name]]
            projection, total, wire, report = zip(*observations, strict=True)
            assert len(set(wire)) == len(set(report)) == 1
            print(
                json.dumps(
                    dict(
                        case=name,
                        arm=arm,
                        cpu=platform.machine(),
                        system=platform.platform(),
                        python=platform.python_version(),
                        pairs=len(total),
                        wire_bytes=wire[0],
                        summary_bytes=report[0],
                        projection=describe(projection),
                        total=describe(total),
                    )
                )
            )


if __name__ == "__main__":
    main()
