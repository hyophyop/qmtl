"""Resolve a recording only after filtering the project catalog by reader."""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from .data_ref import DataRef
from .transport import LIMIT, Failure, decode, encode, fields, identifier, natural


@dataclass(frozen=True, slots=True)
class Entry:
    ref: DataRef
    default: bool
    payload: bytes

    def __post_init__(self):
        if (
            not isinstance(self.ref, DataRef)
            or type(self.default) is not bool
            or not isinstance(self.payload, bytes)
        ):
            raise Failure("invalid_configuration", stage="catalog")


@dataclass(frozen=True, slots=True)
class Catalog:
    visible: tuple[Entry, ...]
    origin: Literal["project", "example"] = "project"

    def sole_default(self, entry: Entry) -> bool:
        return entry.default and sum(1 for e in self.visible if e.default) == 1

    @classmethod
    def for_reader(cls, rows, subject: str):
        identifier(subject)
        if not isinstance(rows, list):
            raise Failure("invalid_configuration", stage="catalog")
        visible = []
        refs = set()
        for row in rows:
            fields(row, {"name", "revision", "readers", "default", "recording"})
            ref = DataRef(row["name"], row["revision"])
            readers = row["readers"]
            if (
                ref in refs
                or type(row["default"]) is not bool
                or not isinstance(row["recording"], dict)
                or not isinstance(readers, list)
                or not all(identifier(x) for x in readers)
            ):
                raise Failure("invalid_configuration", stage="catalog")
            refs.add(ref)
            if subject in readers:
                visible.append(Entry(ref, row["default"], encode(row["recording"])))
        return cls(tuple(sorted(visible, key=lambda x: x.ref)))

    def select(self, key: str | None) -> Entry:
        if key is None:
            choices = [e for e in self.visible if e.default]
        elif isinstance(key, str) and "@" in key:
            ref = DataRef.parse(key)
            choices = [e for e in self.visible if e.ref == ref]
        else:
            name = identifier(key)
            choices = [e for e in self.visible if e.ref.name == name]
        if not choices:
            raise Failure("missing_data", stage="data")
        if len(choices) > 1:
            raise Failure(
                "ambiguous_data",
                stage="data",
                context={"candidates": [str(e.ref) for e in choices]},
            )
        return choices[0]


def example(*, gap: bool) -> dict:
    """A deterministic recording. No runtime dependency on a source checkout."""
    history = [
        dict(at=[-60000 * n] * 3, revision=1, final=True, hlc=[16 if n == 30 else 15, 3, 15])
        for n in reversed(range(60))
        if not (gap and n == 29)
    ]
    events = [
        dict(type="quote", session="day", market="X", seq=n, at=[t] * 3, bid=bid, ask=ask)
        for n, t, bid, ask in (
            (41, 0, 4, 9),
            (41, 0, 4, 9),
            (42, 20, 4, 9),
            (43, 30, 4, 8),
            (44, 40, 4, 9),
            (45, 50, 5, 10),
        )
    ]
    config = dict(cut=0, inventory=1, capacity=4, first_order=8, max_age=100, policy_end=10000)
    return dict(schema=1, config=config, history=history, events=events)


EXAMPLES = Catalog(
    tuple(
        Entry(DataRef(name, 7), not gap, encode(example(gap=gap)))
        for name, gap in (("day1", False), ("gap", True))
    ),
    "example",
)


def manifest(root: Path) -> dict | None:
    """An explicit manifest replaces the examples. An unreadable one fails closed."""
    path = root / "recordings.json"
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    except OSError:
        raise Failure("invalid_configuration", stage="catalog") from None
    try:
        with os.fdopen(fd, "rb") as f:
            info = os.fstat(f.fileno())
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid != os.getuid()
                or info.st_mode & 0o077
                or info.st_size > LIMIT
            ):
                raise Failure("invalid_configuration", stage="catalog")
            data = fields(decode(f.read(LIMIT + 1)), {"schema", "entries"})
            if natural(data["schema"]) != 1:
                raise Failure("unsupported_state_version", stage="catalog")
            return data
    except (OSError, Failure):
        raise Failure("invalid_configuration", stage="catalog") from None


def read_catalog(root: Path, subject: str) -> Catalog:
    data = manifest(root)
    if data is None:
        return EXAMPLES
    try:
        return Catalog.for_reader(data["entries"], subject)
    except Failure:
        raise Failure("invalid_configuration", stage="catalog") from None
