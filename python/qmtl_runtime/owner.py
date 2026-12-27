"""Private process lifetime protocol shared by installed SDKs and the operator CLI."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import select
import signal
import stat
import sys

from .config import MODES
from .rehearsal import listener, idle, review
from .deployment import Deployment, Project
from .layout import provision
from .snapshots import backup, relocate
from .tls import Listener
from .transport import Channel, Address, Failure, encode, decode, LIMIT


def kernel_path() -> Path:
    return Path(os.environ.get("QMTL_KERNEL", Path(__file__).parent / "_bin" / "qmtl-kernel"))


def profile(channel: Channel, mode: str) -> dict:
    return {
        "gateway": channel.address.url(),
        "project": channel.project,
        "token": channel.token,
        "mode": mode,
    }


def _emit(message: dict):
    # Write directly so a cancelled caller never triggers a second flush to
    # its closed pipe during interpreter shutdown.
    pending = memoryview(encode(message) + b"\n")
    while pending:
        pending = pending[os.write(sys.stdout.fileno(), pending) :]


def run(args: argparse.Namespace) -> None:
    if args.command == "review":
        try:
            with args.file.open("rb") as source:
                data = decode(source.read(LIMIT + 1))
        except OSError:
            raise Failure("invalid_input", stage="operator_file") from None
        _emit({"ok": True, "value": review(args.control, data)})
        return
    if args.command == "provision":
        _emit({"ok": True, "value": provision(args.project, args.data, Project.open)})
        return
    if args.command == "backup":
        _emit({"ok": True, "value": backup(args.project, args.to)})
        return
    if args.command == "relocate":
        _emit({"ok": True, "value": relocate(args.project, args.snapshot, args.to)})
        return
    local = args.command == "local"
    tls = (
        None
        if local
        else Listener.configured(
            certificate=args.tls_cert,
            key=args.tls_key,
            ca=args.tls_ca,
            host=args.tls_host,
            listen=args.tls_listen,
        )
    )
    mode = MODES[0] if local else MODES[1]
    cancelled = False

    def stop(*_):
        nonlocal cancelled
        cancelled = True

    def stopping() -> bool:
        # The SDK keeps the write end open. EOF also covers abrupt client exit.
        return cancelled or (local and bool(select.select([sys.stdin], [], [], 0)[0]))

    if local and not all(
        stat.S_ISFIFO(os.fstat(pipe.fileno()).st_mode) for pipe in (sys.stdin, sys.stdout)
    ):
        raise Failure("invalid_configuration", stage="private_pipe")
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    with (
        listener(args.control) as server,
        Deployment(
            args.project,
            kernel_path(),
            mode=mode,
            tls=tls,
            feed=args.feed,
            cancelled=stopping,
            review_capabilities=args.review_capabilities,
            diagnostics=args.control is not None,
        ) as owner,
    ):
        descriptor = profile(owner.client(), mode)
        if tls:
            descriptor.update(
                gateway=Address("https", tls.host, owner.client().address.port).url(),
                ca_pem=tls.ca,
                requires=["d1@1", "trace@1"],
            )
        if local:
            _emit({"ok": True, "value": descriptor})
            while not stopping():
                idle(owner, server)
            return
        path = args.profile
        # Exclusive creation avoids replacing a previous deployment's profile.
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        identity = os.fstat(fd)
        try:
            with os.fdopen(fd, "wb") as out:
                out.write(encode(descriptor))
            _emit(
                {
                    "ok": True,
                    "mode": mode,
                    "project": owner.project.project,
                    "gateway": descriptor["gateway"],
                }
            )
            while not stopping():
                idle(owner, server)
        finally:
            if path.exists() and os.path.samestat(identity, path.lstat()):
                path.unlink()


def main() -> int:
    parser = argparse.ArgumentParser(prog="qmtl-runtime")
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("local", "serve"):
        sub = commands.add_parser(command)
        sub.add_argument(
            "--control",
            type=Path,
            help="optional local operator and failure rehearsal socket in a private directory",
        )
        sub.add_argument("--project", type=Path, required=True)
        sub.add_argument("--feed", choices=["guided", "continuous"], default="guided")
        sub.add_argument(
            "--review-capabilities",
            nargs="*",
            help="Enable only these recording-world review capabilities. Omit for the full set.",
        )
        if command == "serve":
            sub.add_argument("--profile", type=Path, required=True)
            for option in ("--tls-cert", "--tls-key", "--tls-ca"):
                sub.add_argument(option, type=Path)
            sub.add_argument("--tls-listen")
            sub.add_argument("--tls-host")
    check = commands.add_parser(
        "review", help="Review paper campaigns or reconcile a read-only statement."
    )
    check.add_argument("--control", type=Path, required=True)
    check.add_argument("--file", type=Path, required=True)
    setup = commands.add_parser("provision")
    setup.add_argument("--project", type=Path, required=True)
    setup.add_argument("--data", type=Path, required=True)
    for name in ("backup", "relocate"):
        copy = commands.add_parser(name)
        copy.add_argument("--project", type=Path, required=True)
        copy.add_argument("--to", type=Path, required=True)
        if name == "relocate":
            copy.add_argument("--snapshot", type=Path, required=True)
    args = parser.parse_args()
    try:
        run(args)
        return 0
    except Failure as error:
        reason = error
    except OSError:
        reason = Failure("startup_failed", stage="project")
    try:
        _emit(reason.response())
    except BrokenPipeError:
        pass
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
