"""Trade editable targets and partial changes through the installed command examples."""

from .event_cases import FORMS, observations, original, tape
from .event_checks import clients, store
from .event_output_cases import (
    WANT,
    expected,
    invalid,
    recording,
    renamed,
    source,
    verify,
)
from .sdk_conformance import Installed, control, emit, external


def check_imports(install, folder, cmd):
    def edit(action, document):
        path = store(folder, "import", document)
        before = path.read_bytes()
        result = install.invoke([*cmd, "-", action, path, "-", "-"])
        assert path.read_bytes() == before
        return result

    for name, code, port in WANT["invalid"]:
        action, document = invalid(name)
        assert edit(action, document) == dict(error=code, port=port), name
    assert edit("keep_target", original("A")) == source("target")
    assert edit("keep_pair", original("M")) == FORMS["M"]
    for kind, action in [("target", "cap_target"), ("pair", "change_pair")]:
        assert edit(action, renamed(source(kind))) == renamed(expected(kind))


def exchange(install, folder, profile, service, writer, reader, kind):
    is_pair = kind == "pair"
    key = "event" + kind
    data = store(folder, key + "data", recording(kind))

    def run(cmd, action, rule, suffix="", rec=data):
        return install.invoke([*cmd, profile, action, rule, rec, key + suffix])

    authored = store(folder, key + "input", source(kind))
    imported = run(writer, "keep_" + kind, authored)
    assert imported == source(kind)
    sent = store(folder, key + "shared", imported)
    before = sent.read_bytes()
    base = run(writer, "evaluate", sent, "original")
    assert run(reader, "keep_" + kind, sent) == imported
    edit = run(reader, "change_pair" if is_pair else "cap_target", sent)
    assert edit == expected(kind)
    changed = store(folder, key + "edited", edit)
    assert run(writer, "keep_" + kind, changed) == edit
    report = run(reader, "evaluate", changed, "changed")
    assert report == run(writer, "evaluate", changed, "changed")
    reference = report["progress"]
    rows = reference["rows"]
    verify(kind, rows, "edited" if is_pair else "with_quote")
    old = observations(base["progress"]["rows"])
    first = next(
        i
        for i, (left, right) in enumerate(zip(old, observations(rows), strict=True), 1)
        if left != right
    )
    assert first == WANT["stop_after"][kind]

    if is_pair:
        short = run(reader, "boundary_pair", sent)
        assert short == expected(kind, boundary=True)
        path = store(folder, key + "short", short)
        arrived = run(writer, "evaluate", path, "boundary")
        verify(kind, arrived["progress"]["rows"], "boundary")
        rev = store(folder, key + "reverse", recording(kind, reverse=True))
        reordered = run(writer, "evaluate", changed, "reverse", rev)
        verify(kind, reordered["progress"]["rows"], "reordered")
    else:
        bars = store(folder, key + "bars", tape("A"))
        revised = run(writer, "evaluate", changed, "bars", bars)
        verify(kind, revised["progress"]["rows"], "bar")

    control(service, "hold_stage", service="dag", stage="first_record")
    start = run(reader, "simulate", changed)
    prefix = start["progress"]
    n = WANT["stop_after"][kind]
    assert not prefix["complete"] and prefix["rows"] == rows[:n]
    control(service, "crash", service="dag")
    control(service, "start", service="dag")
    final = run(writer, "recover", changed)
    assert final == run(reader, "recover", changed)
    assert final["receipt"] == start["receipt"]
    assert final["receipt"]["graph"] == report["receipt"]["graph"]
    result = final["progress"]
    assert result["complete"] and not result["trading"]
    assert result["rows"] == rows and result["orders"] == reference["hypothetical"]
    assert sent.read_bytes() == before and run(reader, "evaluate", sent, "original") == base
    return dict(
        kind=kind,
        original_bytes=len(before),
        edited_bytes=changed.stat().st_size,
        first_difference=first,
        stopped=n,
        rows=len(rows),
        commands=len(result["orders"]),
    )


def event_output_checks(install: Installed):
    folder = install.root / "event_outputs"
    folder.mkdir()
    python, rust = clients(install)
    for cmd in (python, rust):
        check_imports(install, folder, cmd)
    reports = []
    for i, (writer, reader) in enumerate(((python, rust), (rust, python))):
        with external(install, f"eventout{i}") as (profile, service):
            for kind in ("target", "pair"):
                reports.append(exchange(install, folder, profile, service, writer, reader, kind))
    assert reports[:2] == reports[2:]
    emit(stage="event_outputs", recoveries=reports, refusals=2 * len(WANT["invalid"]), trade=False)
