"""A canonical immutable recording reference, shared by SDK and catalog."""

from __future__ import annotations

from dataclasses import dataclass

from .transport import Failure, identifier, natural


@dataclass(frozen=True, slots=True, order=True)
class DataRef:
    name: str
    revision: int

    def __post_init__(self):
        identifier(self.name)
        if not natural(self.revision):
            raise Failure("invalid_reference", stage="data")

    def __str__(self):
        return f"{self.name}@{self.revision}"

    @classmethod
    def parse(cls, value):
        if not isinstance(value, str):
            raise Failure("invalid_reference", stage="data")
        name, sep, number = value.partition("@")
        if (
            not sep
            or not 1 <= len(number) <= 19
            or not number.isascii()
            or not number.isdigit()
            or number[0] == "0"
        ):
            raise Failure("invalid_reference", stage="data")
        return cls(name, int(number))
