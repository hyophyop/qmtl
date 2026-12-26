"""A different shell GHC or stale kernel must not attest a Cabal package."""

import json

import pytest

from scripts import build_identity


def test_cabal_kernel_and_metadata_are_linked(tmp_path, monkeypatch):
    built = tmp_path / "exe"
    installed = tmp_path / "wheel"
    built.write_bytes(b"target")
    installed.write_bytes(b"target")
    info = dict(
        compiler=dict(flavour="ghc", id="ghc-9.14.1", **{"abi-tag": "test"}),
        **{"cabal-version": "3.18.2.0"},
    )

    def project(args, *, cwd, text):
        assert cwd == build_identity.ROOT and text
        return {
            ("cabal", "path", "--compiler-info", "--output-format=json"): json.dumps(info),
            ("cabal", "list-bin", "exe:qmtl-kernel"): str(built),
        }[tuple(args)]

    monkeypatch.setattr(build_identity.subprocess, "check_output", project)
    assert build_identity.compiler_metadata(installed) == dict(
        ghc="9.14.1", cabal="3.18.2.0", compiler_abi="test"
    )
    installed.write_bytes(b"staler")
    with pytest.raises(ValueError, match="does not match"):
        build_identity.compiler_metadata(installed)
    info["compiler"]["id"] = "unset"
    with pytest.raises(ValueError, match="No GHC"):
        build_identity.compiler_metadata(built)
