"""Prove recovery outside a disposable Linux sender's failure domain.

Docker Desktop forwards the guest to the loopback-only test recorder. No
volumes or application directories are shared. This is a host loss simulation,
not an availability claim for independent physical machines or regions.
"""

import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import platform
import secrets
import socket
import ssl
import subprocess
import tempfile
from time import perf_counter_ns

from qmtl_runtime.dispatch import Authority, Journal, command_record, recoverable
from qmtl_runtime.transport import decode, encode

from .dispatch_cases import config, fact, prepared, record, request, send
from .private_ca import issuer


def ensure(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def docker(*args):
    return subprocess.run(
        ["docker", *args], check=True, timeout=30, capture_output=True, text=True
    ).stdout.strip()


@contextmanager
def disposable(image, trust, role):
    key = secrets.token_hex(24)
    name = "qmtl-sender-" + secrets.token_hex(10)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(trust.chain, trust.key)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        listener.settimeout(20)
        env = {
            "ca": trust.ca.read_text(),
            "identity": key,
            "port": listener.getsockname()[1],
            "role": role,
        }
        program = Path(__file__).with_name("recording_guest.py").read_text()
        cmd = [
            "docker",
            "run",
            "--pull",
            "never",
            "--name",
            name,
            "-i",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,nodev,size=1m",
            "--security-opt=no-new-privileges",
            "--cap-drop=ALL",
            "--user",
            "65534:65534",
            image,
            "python3",
            "-I",
            "-c",
            program,
        ]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL) as proc:
            try:
                proc.stdin.write(encode(env) + b"\n")
                proc.stdin.close()
                peer, _ = listener.accept()
                with peer:
                    peer.settimeout(15)
                    with (
                        context.wrap_socket(peer, server_side=True) as link,
                        link.makefile("rb") as source,
                    ):

                        def receive():
                            return decode(source.readline(8192))

                        def transmit(row):
                            link.sendall(encode(row) + b"\n")

                        hello = receive()
                        ensure(
                            secrets.compare_digest(hello["identity"], key)
                            and hello["role"] == role
                            and hello["empty"],
                            "sender identity or storage mismatch",
                        )
                        ensure(
                            not json.loads(docker("inspect", "-f", "{{json .Mounts}}", name)),
                            "host storage visible to guest",
                        )
                        yield hello["system"], transmit, receive, name
                if role == "recover":
                    ensure(proc.wait(timeout=10) == 0, "replacement failed")
            finally:
                subprocess.run(
                    ["docker", "rm", "-f", name], capture_output=True, timeout=15, check=False
                )
                if proc.poll() is None:
                    proc.kill()
                proc.wait(timeout=10)
                ensure(
                    not docker("ps", "-a", "--filter", f"name=^/{name}$", "-q"), "sender still present"
                )


def execute(root: Path, image, kernel):
    r = request()
    cfg = config(required="host")
    proof = root / "witness"
    trust = issuer(root / "tls")
    with Journal(root / "insufficient", kernel, cfg, create=True) as control:
        record(control, prepared(r))
        denied = control.apply("dispatch", send(r))
        ensure(
            denied.outbound is None and denied.frame["reason"] == "recovery_required",
            "sender-local evidence escaped",
        )
    with Journal(proof, kernel, cfg, create=True, location=Authority.INDEPENDENT) as witness:
        record(witness, prepared(r))
        with disposable(image, trust, "send") as (guest, transmit, receive, name):
            begin = perf_counter_ns()
            result = witness.apply("dispatch", send(r))
            committed = perf_counter_ns()
            ensure(result.outbound is not None, "missing host evidence")
            transmit(decode(result.outbound))
            received = receive()["record"]
            observed = perf_counter_ns()
            ensure(encode(received) == result.outbound, "receiver diverged")
            docker("kill", "--signal", "KILL", name)
            ensure(docker("inspect", "-f", "{{.State.ExitCode}}", name) == "137", "sender survived")
    removed = perf_counter_ns()
    with Journal(proof, kernel, cfg, location=Authority.INDEPENDENT) as replacement:
        prefix = replacement.read()
        original = prefix.frames[-1]
        recovered = command_record(original)
        ensure(recovered == received and recovered["consumed"], "incomplete recovery")
        restored = perf_counter_ns()
        advanced = replacement.apply("handover", fact(5, "transfer", epoch=1)).frame
        retry = replacement.apply("dispatch", send(r))
        stale = replacement.apply("late", send(r, 6))
        ensure(
            retry.duplicate
            and retry.outbound is None
            and stale.outbound is None
            and stale.frame.get("reason") == "ownership_lost",
            "authority restored",
        )
        decision = recoverable(advanced)
        ensure(decision["epoch"] == 2 and decision["reserved"] == 10, "limit reassigned")
        recovery = {**decision, "digest": recovered["digest"], "resends": 0}
        with disposable(image, trust, "recover") as (new_guest, transmit, receive, _):
            transmit(recovery)
            ensure(receive() == {"restored": received["digest"]}, "wrong restoration")
            confirmed = perf_counter_ns()
    return {
        "host": [platform.system(), platform.release(), platform.machine()],
        "sender": guest,
        "replacement": new_guest,
        "image": docker("image", "inspect", "-f", "{{.Id}}", image),
        "coverage": "independent journal, separate kernel, Docker Desktop sender and tmpfs lost",
        "control": denied.frame["reason"],
        "same_request_duplicate": retry.duplicate,
        "old_epoch": stale.frame["reason"],
        "before_loss": recovered,
        "after_loss": recovery,
        "elapsed_ns": [t - begin for t in (committed, observed, removed, restored, confirmed)],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    parser.add_argument("--kernel", type=Path)
    args = parser.parse_args()
    if args.kernel is None:
        import qmtl_runtime

        args.kernel = Path(qmtl_runtime.__file__).parent / "_bin/qmtl-kernel"
    with tempfile.TemporaryDirectory(prefix="qmtl-witness-") as root:
        print(json.dumps(execute(Path(root), args.image, args.kernel), indent=2))


if __name__ == "__main__":
    main()
