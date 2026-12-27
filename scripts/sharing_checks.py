"""Edit a registered formula across SDKs. Interrupt before and after a reply."""

import shutil

from .event_checks import clients, store
from .sdk_conformance import ROOT, Installed, control, emit, external
from .sharing_cases import INPUT, WANT, declaration, tape, verify, without_calls


def sharing_checks(install: Installed):
    python, rust = clients(install)
    shutil.copy2(ROOT / "examples/python/operations.py", install.root / "operations.py")
    authors = ([install.tools / "python", "operations.py"], [install.tools / "qmtl-operations"])
    folder = install.root / "sharing"
    folder.mkdir()
    data = store(folder, "recording", tape())
    for i, value in enumerate(INPUT["invalid"]):
        raw = declaration()
        raw["decision"]["share_calls"] = value
        path = store(folder, f"bad{i}", raw)
        before = path.read_bytes()
        for cmd in (python, rust):
            code, port = WANT["invalid"]
            assert install.invoke([*cmd, "-", "read", path, "-", "-"]) == dict(
                error=code, port=port
            )
            assert path.read_bytes() == before

    restored = []
    for i, (writer, reader) in enumerate(((python, rust), (rust, python))):
        shared = install.invoke([*authors[i], "-", "sharing", folder, "-"])
        assert shared == declaration()
        rule = store(folder, "shared", shared)
        separate = install.invoke([*authors[1 - i], "-", "separate", folder, "-"])
        assert separate == declaration(False)
        original = store(folder, "separate", separate)
        with external(install, f"share{i}") as (profile, service):

            def run(cmd, action, source, key):
                return install.invoke([*cmd, profile, action, source, data, key])

            old = run(writer, "evaluate", original, "old")
            actual = run(reader, "evaluate", rule, "new")
            assert actual["receipt"]["graph"] != old["receipt"]["graph"]
            before = old["progress"]["rows"]
            after = actual["progress"]["rows"]
            verify(before, "separate")
            verify(after)
            assert without_calls(after) == without_calls(before)
            for n, stop in enumerate(("first_call", "first_result")):
                control(service, "hold_stage", service="dag", stage=stop)
                partial = run(reader, "simulate", rule, stop)
                first = partial["progress"]
                assert not first["complete"] and len(first["rows"]) == n
                assert len(first["trace"]["pending"]) == 1 - n
                control(service, "crash", service="dag")
                control(service, "start", service="dag")
                complete = run(writer, "recover", rule, stop)
                assert run(reader, "recover", rule, stop) == complete
                assert complete["receipt"] == partial["receipt"]
                final = complete["progress"]
                assert final["complete"] and not final["trading"] and not final["trace"]["pending"]
                assert final["rows"][:n] == first["rows"]
                keys = verify(final["rows"])
                assert first["trace"]["pending"] == keys[: 1 - n]
                assert without_calls(final["rows"]) == without_calls(after)
                assert final["orders"] == actual["progress"]["hypothetical"]
                restored.append([n, len(keys), len(final["orders"])])
    emit(stage="sharing", recoveries=restored, refusals=2 * len(INPUT["invalid"]), trade=False)
