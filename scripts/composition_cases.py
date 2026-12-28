"""Produce the same malformed declarations for source and package tests."""

from copy import deepcopy


def invalid_declaration(data, index):
    program = deepcopy(data["strategy"])
    d = program["decision"]
    kind, v = data["invalid_at"][index]
    match kind:
        case "guard":
            d["output"][1] = v
        case "output":
            d["output"] = v
        case "update":
            d["updates"] = [v]
        case "double":
            d["updates"] = [v, v]
        case "inactive":
            d["output"][3] = v
        case _:
            raise AssertionError(kind)
    return program
