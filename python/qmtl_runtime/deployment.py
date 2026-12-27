"""Operator-owned services. Only this object may stop its child processes."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass
import errno
import os
from pathlib import Path
import secrets
import signal
import socket
import subprocess
import sys
import time

from .artifact import artifact
from .review_capabilities import ReviewCapabilities
from .config import COMPONENTS, NEEDS, SERVICES, Settings, credential, mode_name, validate_peer
from .journal import SCHEMA, exclusive
from .layout import StorageLayout, available_root, persist, verify_journal
from .tls import Listener, client_context
from .startup import Observation, Startup
from .storage import Quest, start_questdb
from .transport import Address, Channel, Failure, decode, encode, fields, identifier


def assign_addresses() -> dict[str, Address]:
    with ExitStack() as reserved:

        def free_port() -> Address:
            sock = reserved.enter_context(socket.socket())
            sock.bind(("127.0.0.1", 0))
            return Address("http", "127.0.0.1", sock.getsockname()[1])

        return {name: free_port() for name in COMPONENTS}


@dataclass(frozen=True, repr=False, slots=True)
class Project:
    root: Path
    project: str
    keys: dict[str, str]
    operator: str
    custody: str

    @classmethod
    def create(cls, root: Path, project: str) -> Project:
        path = root / "identity.json"
        if path.exists():
            raise Failure("configuration_mismatch", stage="identity")
        persist(
            path,
            {
                "project": identifier(project),
                "keys": {k: secrets.token_urlsafe(32) for k in SERVICES},
                "operator": secrets.token_urlsafe(32),
                "custody": secrets.token_hex(24),
            },
        )
        return cls.open(root)

    @classmethod
    def open(cls, root: Path) -> Project:
        path = root / "identity.json"
        if not path.exists():
            return cls.create(root, secrets.token_hex(16))
        if path.is_symlink() or path.stat().st_mode & 0o077:
            raise Failure("invalid_configuration", stage="private_file")
        raw = fields(decode(path.read_bytes()), {"project", "keys", "operator"}, {"custody"})
        keys = fields(raw["keys"], set(SERVICES))
        return cls(
            root,
            identifier(raw["project"]),
            {k: credential(v) for k, v in keys.items()},
            credential(raw["operator"]),
            # Legacy projects predate paper execution and use their stable initial ID.
            identifier(raw.get("custody", raw["project"])),
        )


def _stop(child: subprocess.Popen, *, crash: bool = False):
    # Only address process groups created by this deployment. Never use a PID
    # supplied by a client, a log or a stale file.
    if child.poll() is None:
        try:
            if crash:
                os.killpg(child.pid, signal.SIGKILL)
            else:
                child.terminate()
            child.wait(timeout=8)
        except subprocess.TimeoutExpired:
            os.killpg(child.pid, signal.SIGKILL)
            child.wait(timeout=4)
        except ProcessLookupError:
            child.wait(timeout=4)
    if child.stdin:
        child.stdin.close()


class Deployment:
    """An explicit single-host deployment. A distributed client never calls this."""

    def __init__(
        self,
        root: Path,
        kernel: Path,
        *,
        mode: str,
        feed: str = "guided",
        addresses: dict[str, Address] | None = None,
        diagnostics: bool = False,
        review_capabilities: list[str] | None = None,
        tls: Listener | None = None,
        cancelled: Callable[[], bool] = lambda: False,
    ):
        self.root = root.resolve()
        self.kernel_source = kernel.resolve()
        self.kernel = self.kernel_source
        self.data = self.root
        self.mode = mode_name(mode)
        self.feed = feed
        self.addresses = assign_addresses() if addresses is None else fields(addresses, set(COMPONENTS))
        self.tls = tls
        self.build: str | None = None
        if tls:
            if self.mode != "distributed":
                raise Failure("invalid_configuration", stage="tls")
            self.addresses = {
                **self.addresses,
                "gateway": Address("https", tls.listen, self.addresses["gateway"].port),
            }
        if len(set(self.addresses.values())) != len(COMPONENTS):
            raise Failure("invalid_configuration", stage="addresses")
        self.diagnostics = diagnostics
        self.review = (
            ReviewCapabilities()
            if review_capabilities is None
            else ReviewCapabilities.read(review_capabilities)
        )
        self._initialized = False
        self.cancelled = cancelled
        self.children: dict[str, subprocess.Popen] = {}
        self._resources: ExitStack | None = None
        self.project: Project | None = None

    @property
    def owned(self) -> tuple[str, ...]:
        return tuple(self.children)

    def _identity(self) -> Project:
        if self.project is None or self._resources is None:
            raise Failure("not_started", stage="deployment")
        return self.project

    def client(self) -> Channel:
        return self._channel("gateway")

    def _channel(self, name: str, operator: bool = False) -> Channel:
        project = self._identity()
        token = project.operator if operator else project.keys[name]
        trust = client_context(self.tls.ca) if name == "gateway" and self.tls else None
        return Channel(
            self.addresses[name],
            token,
            project.project,
            trust=trust,
            artifact=self.build if name != "gateway" else None,
        )

    def operate(self, name: str, command: dict) -> dict:
        if name != "world" and (name not in ("events", "gateway", "dag") or not self.diagnostics):
            raise Failure("forbidden", stage="operator")
        return self._channel(name, True).call(command)

    def configuration(self, role: str) -> dict:
        project = self._identity()
        dependencies = NEEDS[role]
        cfg = {
            "role": role,
            "project": project.project,
            "custody": project.custody,
            "mode": self.mode,
            "root": str(self.data / role),
            "kernel": str(self.kernel),
            "bind": self.addresses[role].url(),
            "incoming": {"researcher" if role == "gateway" else "internal": project.keys[role]},
            "dependencies": {k: self.addresses[k].url() for k in dependencies},
            "keys": {k: project.keys[k] for k in dependencies if k != "questdb"},
            "feed": self.feed,
        }
        if role == "world" or (role in ("events", "gateway", "dag") and self.diagnostics):
            cfg["operator"] = project.operator
            if role == "world" and self.diagnostics:
                cfg["diagnostics"] = True
        if role == "world":
            cfg["review_capabilities"] = self.review.wire()
        if role == "gateway" and self.tls:
            cfg["tls"] = self.tls.certificate.wire()
        Settings.parse(cfg)
        return cfg

    def _spawn(self, role: str) -> subprocess.Popen:
        if role == "questdb":
            return start_questdb(self.data / "questdb", self.addresses[role])
        cfg = self.configuration(role)
        with (self.root / f"{role}.log").open("ab") as log:
            child = subprocess.Popen(
                [sys.executable, "-m", "qmtl_runtime.service"],
                stdin=subprocess.PIPE,
                stdout=log,
                stderr=log,
                start_new_session=True,
            )
        try:
            with child.stdin as stream:
                stream.write(encode(cfg))
        except BaseException:
            _stop(child)
            raise
        return child

    def start(self, role: str) -> None:
        self._identity()
        if role not in COMPONENTS or role in self.children:
            raise Failure("invalid_configuration", stage="start")
        if role in SERVICES and self._initialized:
            verify_journal(
                self.data / role / "state.sqlite", role, self._identity().project, schema=SCHEMA
            )
        try:
            # Reject an already occupied address before sending a credential or
            # initializing a database. The child still has to bind successfully.
            addr = self.addresses[role]
            with socket.socket() as probe:
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                probe.bind((addr.host, addr.port))
            child = self._spawn(role)
            self.children[role] = child
            self._wait_until_ready(role, child)
        except OSError as exc:
            self.stop(role)
            reason = "address_in_use" if exc.errno == errno.EADDRINUSE else "startup_failed"
            raise Failure(reason, stage=role) from None
        except BaseException:
            self.stop(role)
            raise

    def _wait_until_ready(self, role: str, child: subprocess.Popen) -> None:
        startup = Startup.started(role, time.monotonic_ns())

        def remaining(probe: Observation) -> float:
            status = probe if child.poll() is None else Observation.EXITED
            cancelled = self.cancelled()
            return startup.remaining(time.monotonic_ns(), status, cancelled=cancelled)

        while True:
            remaining(Observation.WAITING)
            try:
                if role == "questdb":
                    Quest(self.addresses[role]).prepare()
                elif validate_peer(self._channel(role), role, self.mode)["artifact"] != self.build:
                    raise Failure("configuration_mismatch", stage="artifact")
            except Failure as error:
                if error.code not in ("storage_unavailable", "connection_failed"):
                    raise
                time.sleep(min(0.05, remaining(Observation.WAITING)))
            else:
                remaining(Observation.READY)
                return

    def stop(self, role: str, *, crash: bool = False) -> None:
        if role in self.children:
            _stop(self.children[role], crash=crash)
            del self.children[role]

    def __enter__(self):
        if self._resources is not None:
            raise Failure("project_busy", stage="deployment")
        self.kernel = self.kernel_source
        if not self.kernel.is_file() or not os.access(self.kernel, os.X_OK):
            raise Failure("kernel_unavailable", stage="preflight")
        if self.feed not in ("guided", "continuous"):
            raise Failure("invalid_configuration", stage="feed")
        self._resources = ExitStack()
        try:
            self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
            self._resources.enter_context(exclusive(self.root / "project.lock"))
            available_root(self.root)
            self.project = Project.open(self.root)
            placement = StorageLayout.open(self.root, self.project.project)
            self._initialized = False
            self.data = placement.data
            self.kernel = placement.kernel(self.kernel_source)
            self.build = artifact(self.kernel)
            for role in COMPONENTS:
                if self.cancelled():
                    raise Failure("cancelled", stage=role)
                self._resources.callback(self.stop, role)
                self.start(role)
            placement.retain(self.mode, self.feed, self.addresses, self.kernel, self.build)
            self._initialized = True
            return self
        except BaseException:
            self.close()
            raise

    def close(self):
        if self._resources is not None:
            try:
                self._resources.close()
            finally:
                self.project = None
                self._resources = None

    def __exit__(self, *exc):
        self.close()
