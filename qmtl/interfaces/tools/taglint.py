#!/usr/bin/env python
"""Validate TAGS metadata for node modules."""

from __future__ import annotations

import argparse
import ast
import json
import os
import sys
from collections import OrderedDict
from typing import Any, Dict, Iterator, List, Tuple

from qmtl.utils.i18n import _, language_source, set_language

REQUIRED_KEYS = ["scope", "family", "interval", "asset"]
RECOMMENDED_KEYS = ["window", "price", "side", "target_horizon", "label"]
VALID_SCOPES = {"indicator", "signal", "performance", "portfolio", "generator", "transform"}
INTERVAL_NORMALIZATION = {
    "60s": "1m",
    "60": "1m",
    "1m": "1m",
    "300s": "5m",
    "300": "5m",
    "5m": "5m",
    "3600s": "1h",
    "3600": "1h",
    "1h": "1h",
    "86400s": "1d",
    "86400": "1d",
    "1d": "1d",
}
CANONICAL_INTERVALS = {"1m", "5m", "1h", "1d"}


def normalize_interval(value: Any) -> Tuple[str, bool]:
    """Return normalized interval and validity."""
    if isinstance(value, (int, float)):
        value = str(int(value))
    if isinstance(value, str):
        value = value.lower()
        if value in INTERVAL_NORMALIZATION:
            norm = INTERVAL_NORMALIZATION[value]
            return norm, True
    return str(value), value in CANONICAL_INTERVALS


def load_tags(path: str) -> Tuple[Dict[str, Any], ast.Assign | None, ast.Module]:
    with open(path, "r", encoding="utf-8") as f:
        src = f.read()
    tree = ast.parse(src)
    tags_node = None
    tags: Dict[str, Any] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "TAGS":
                    if isinstance(node.value, ast.Dict):
                        try:
                            tags = ast.literal_eval(node.value)
                        except Exception:
                            tags = {}
                    tags_node = node
    return tags, tags_node, tree


def validate_tags(tags: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """Return normalized tags and a list of validation errors."""
    errors: List[str] = []
    fixed_tags: Dict[str, Any] = {}
    for key, val in tags.items():
        normalized_key, normalized_val, key_errors = _normalize_tag_entry(key, val)
        errors.extend(key_errors)
        if normalized_key is None:
            continue
        fixed_tags[normalized_key] = normalized_val
    errors.extend(_missing_key_errors(fixed_tags))
    return fixed_tags, errors


def write_tags(path: str, tree: ast.Module, node: ast.Assign | None, tags: Dict[str, Any]):
    ordered = _order_tags(tags)
    dict_str = json.dumps(ordered, indent=4)
    lines = dict_str.splitlines()
    tag_lines = ["TAGS = " + lines[0]] + ["    " + l for l in lines[1:]]
    with open(path, "r", encoding="utf-8") as f:
        src_lines = f.read().splitlines()
    if node is None:
        insert_line = 0
        if tree.body and isinstance(tree.body[0], ast.Expr) and isinstance(tree.body[0].value, ast.Constant) and isinstance(tree.body[0].value.value, str):
            end_lineno = tree.body[0].end_lineno
            if end_lineno is not None:
                insert_line = end_lineno
        new_lines = src_lines[:insert_line] + ["", *tag_lines, ""] + src_lines[insert_line:]
    else:
        new_lines = src_lines
        new_lines[node.lineno - 1 : node.end_lineno] = tag_lines
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(new_lines) + "\n")


def apply_fixes(path: str, tags: Dict[str, Any], tree: ast.Module, node: ast.Assign | None) -> None:
    """Write normalized tags to disk, adding placeholders for missing keys."""
    fixed = dict(tags)
    keys = REQUIRED_KEYS + RECOMMENDED_KEYS if node is None else REQUIRED_KEYS
    for key in keys:
        fixed.setdefault(key, "TODO")
    write_tags(path, tree, node, fixed)


def _normalize_tag_entry(key: Any, value: Any) -> tuple[str | None, Any, list[str]]:
    errors: list[str] = []
    normalized_key = str(key).lower()
    if isinstance(value, list):
        errors.append(_("{key}: lists are not allowed").format(key=key))
        return None, None, errors

    normalized_val = value.lower() if isinstance(value, str) else value
    if normalized_key == "interval":
        normalized_val, interval_errors = _normalize_interval_value(value, normalized_val)
        errors.extend(interval_errors)
    if normalized_key == "scope" and isinstance(normalized_val, str) and normalized_val not in VALID_SCOPES:
        errors.append(_("scope '{value}' is invalid").format(value=normalized_val))
    if key != normalized_key or (isinstance(value, str) and value != normalized_val):
        errors.append(_("{key}: keys and string values must be lowercase").format(key=key))
    return normalized_key, normalized_val, errors


def _normalize_interval_value(raw_value: Any, normalized_val: Any) -> tuple[Any, list[str]]:
    errors: list[str] = []
    norm, ok = normalize_interval(normalized_val)
    if not ok:
        errors.append(_("interval value '{value}' is invalid").format(value=raw_value))
        return normalized_val, errors
    if norm != normalized_val:
        errors.append(
            _("interval '{value}' not normalized (expected {expected})").format(
                value=raw_value, expected=norm
            )
        )
        normalized_val = norm
    return normalized_val, errors


def _missing_key_errors(fixed_tags: Dict[str, Any]) -> list[str]:
    errors: list[str] = []
    for req in REQUIRED_KEYS:
        if req not in fixed_tags:
            errors.append(_("missing required key: {key}").format(key=req))
    return errors


def _order_tags(tags: Dict[str, Any]) -> OrderedDict:
    ordered = OrderedDict()
    for key in REQUIRED_KEYS + RECOMMENDED_KEYS:
        if key in tags:
            ordered[key] = tags[key]
    for key, val in tags.items():
        if key not in ordered:
            ordered[key] = val
    return ordered


def lint_file(path: str, fix: bool = False) -> Tuple[bool, str]:
    tags, node, tree = load_tags(path)
    if node is None:
        if fix:
            apply_fixes(path, {}, tree, None)
            return True, ""
        return False, _("missing TAGS dict")

    fixed_tags, errors = validate_tags(tags)
    if fix:
        apply_fixes(path, fixed_tags, tree, node)
        return True, ""
    return not errors, "\n".join(errors)


def iter_py_files(path: str) -> Iterator[str]:
    if os.path.isdir(path):
        for root, _subdirs, files in os.walk(path):
            for name in files:
                if name.endswith(".py") and name != "__init__.py":
                    yield os.path.join(root, name)
    else:
        if path.endswith(".py") and os.path.basename(path) != "__init__.py":
            yield path


def main(argv: list[str] | None = None):
    if language_source() is None:
        set_language(None)
    setattr(argparse, "_", _)
    parser = argparse.ArgumentParser(description=_("Lint TAGS dictionaries"))
    setattr(parser, "_", _)
    parser.add_argument("files", nargs="+", help=_("Files or directories to lint"))
    parser.add_argument("--fix", action="store_true", help=_("Attempt to fix issues"))
    args = parser.parse_args(argv)

    ok = True
    for target in args.files:
        for file in iter_py_files(target):
            valid, msg = lint_file(file, fix=args.fix)
            if not valid:
                ok = False
                if msg:
                    for line in msg.splitlines():
                        print(
                            _("{path}: {message}").format(path=file, message=line),
                            file=sys.stderr,
                        )
                else:
                    print(_("{path}: error").format(path=file), file=sys.stderr)
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
