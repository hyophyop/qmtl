"""Exchange declarations between the two installed SDKs without a checkout."""

import json
import shutil

from .event_cases import (
    FORMS,
    INPUT,
    WANT,
    invalid,
    observations,
    original,
    review_tape,
    tape,
    verify,
)
from .sdk_conformance import ROOT, Installed, control, emit, external


def store(folder, name, document):
    path = folder / name
    path.write_text(json.dumps(document, sort_keys=True, separators=(",", ":")))
    return path


def clients(install: Installed):
    py = [install.tools / "python", "event_rules.py"]
    rs = [install.tools / "qmtl-event-rules"]
    shutil.copy2(ROOT / "examples/python/event_rules.py", install.root / py[-1])
    return py, rs


def event_checks(install: Installed):
    py, rs = clients(install)
    directory = install.root / "event_rules"
    directory.mkdir()
    for cmd in (py, rs):
        assert install.invoke([*cmd, "-", "declare", "-", "-", "-"]) == FORMS
        for name, code, port in WANT["invalid"]:
            path = store(directory, name, invalid(name))
            before = path.read_bytes()
            assert install.invoke([*cmd, "-", "read", path, "-", "-"]) == {
                "error": code,
                "port": port,
            }, name
            assert path.read_bytes() == before
    reports = []
    for i, (writer, reader) in enumerate(((py, rs), (rs, py))):
        with external(install, f"event{i}") as (profile, service):
            for name in WANT["canonical"]:
                key = f"event{i}{name}"
                source = store(directory, key + "base", original(name))
                data = store(directory, key + "tape", tape(name))

                def use(cmd, action, rule=source, suffix="", recording=data):
                    return install.invoke([*cmd, profile, action, rule, recording, key + suffix])

                # The reader receives the author's expansion, not a provider-specific instruction.
                sent = FORMS.get(name, original(name))
                exchanged = store(
                    directory, key + "out", use(writer, "read", store(directory, key + "in", sent))
                )
                assert use(reader, "read", exchanged) == sent
                base = use(writer, "evaluate", suffix="base")
                again = use(reader, "evaluate", exchanged, "base")
                assert base["receipt"] == again["receipt"]
                verify(name, base["progress"]["rows"], edited=False)
                if name in FORMS:
                    stricter = store(directory, key + "strict", use(reader, "stricter", exchanged))
                    cut = use(writer, "evaluate", stricter, "cut")
                    assert cut["receipt"]["graph"] != base["receipt"]["graph"]
                    key_name = "threshold" if name == "A" else "minimum"
                    assert observations(cut["progress"]["rows"]) == WANT[name][key_name]
                changed = use(reader, "edit", exchanged)
                edited = store(directory, key + "edit", changed)
                assert use(writer, "read", edited) == changed
                expected = use(writer, "evaluate", edited, "expected")
                assert expected["receipt"]["graph"] != base["receipt"]["graph"]
                verify(name, expected["progress"]["rows"], edited=True)
                if name == "A":
                    assert use(reader, "review", edited, "review") == dict(
                        zip(("error", "port"), WANT[name]["review"], strict=True)
                    )
                if name == "M":
                    fresh = store(directory, key + "valid", review_tape())
                    for suffix, rec, state in (
                        ("valid", fresh, "review"),
                        ("late", data, "expired_review"),
                    ):
                        check = use(reader, "review", edited, suffix, rec)["progress"]
                        assert check["state"] == WANT[name][state] and not check["orders"]

                stop = "first_judgment" if name == "A" else "first_record"
                control(service, "hold_stage", service="dag", stage=stop)
                earlier = use(reader, "simulate", edited)
                initial = earlier["progress"]
                assert not initial["complete"] and len(initial["rows"]) == INPUT["stop_after"][name]
                control(service, "crash", service="dag")
                control(service, "start", service="dag")
                later = use(writer, "recover", edited)
                assert later == use(reader, "recover", edited)
                assert later["receipt"] == earlier["receipt"]
                final = later["progress"]
                assert final["complete"] and not final["trading"]
                assert expected["receipt"]["graph"] == later["receipt"]["graph"]
                assert final["rows"] == expected["progress"]["rows"]
                assert initial["rows"] == final["rows"][: len(initial["rows"])]
                assert final["orders"] == expected["progress"]["hypothetical"]
                reports.append(
                    [name, exchanged.stat().st_size, edited.stat().st_size, len(final["orders"])]
                )
    assert reports[:3] == reports[3:]
    emit(
        stage="event_rules",
        recoveries=len(reports),
        changed_conditions=2 * len(FORMS),
        declarations=reports[:3],
        refusals=2 * len(WANT["invalid"]),
        trade=False,
    )
