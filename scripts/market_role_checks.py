"""Exchange checked market edits and recover the first simulated order in the other SDK."""

from .event_checks import clients, store
from .market_role_cases import ROLES, WANT, failures, recording, source, verify
from .sdk_conformance import Installed, control, emit, external


def edit(install, cmd, path, primary, peer=None):
    return install.invoke([*cmd, "-", "markets", path, primary, "-" if peer is None else peer])


def round_trip(install, folder, writer, reader, name):
    old = source(name)
    sent = store(folder, name + "old", old)
    original = sent.read_bytes()
    roles = ROLES[name]
    result = edit(install, reader, sent, *roles)
    assert "error" not in result, (name, result)
    changed = result["changed"]
    assert result["primary"] == old["markets"][0]
    assert result["peer"] == (old["markets"][1] if len(old["markets"]) == 2 else None)
    assert changed["markets"] == roles and changed["triggers"] == old["triggers"]
    assert [p[0] for p in changed["ports"]] == WANT["ports"][name]
    moved = store(folder, name + "new", changed)
    reverse = edit(install, writer, moved, *old["markets"])
    assert reverse == dict(
        primary=roles[0], peer=roles[1] if len(roles) == 2 else None, changed=old
    )
    assert edit(install, writer, moved, *roles)["changed"] == changed
    assert sent.read_bytes() == original
    return sent, moved


def recover(install, folder, profile, service, writer, reader, name, sent, moved, *, swap):
    key = name + ("swap" if swap else "rename")
    raw = store(folder, key + "raw", recording(name))
    tape = raw if swap else store(folder, key + "moved", recording(name, rename=True))

    def run(cmd, action, *, original=False):
        rule, data = (sent, raw) if original else (moved, tape)
        request = key + ("initial" if original else action if action == "evaluate" else "paper")
        return install.invoke([*cmd, profile, action, rule, data, request])

    before = run(writer, "evaluate", original=True)
    verify(name, before["progress"]["rows"], original=True)
    edited = run(reader, "evaluate")
    assert edited == run(writer, "evaluate")
    assert edited["receipt"]["graph"] != before["receipt"]["graph"]
    reference = edited["progress"]
    rows = reference["rows"]
    verify(name, rows, swap=swap)
    if not swap:
        for a, b in zip(before["progress"]["rows"], rows, strict=True):
            for field in ("private", "reserved", "inventory", "intent", "target"):
                assert a.get(field) == b.get(field), (name, field)
    control(service, "hold_stage", service="dag", stage="first_record")
    start = run(reader, "simulate")
    cut = (WANT["swapped"]["commands"] if swap else WANT["commands"][name])[0][0]
    assert not start["progress"]["complete"] and start["progress"]["rows"] == rows[:cut]
    control(service, "crash", service="dag")
    control(service, "start", service="dag")
    final = run(writer, "recover")
    assert final == run(reader, "recover") and final["receipt"] == start["receipt"]
    assert final["receipt"]["graph"] == edited["receipt"]["graph"]
    result = final["progress"]
    assert result["complete"] and not result["trading"]
    assert result["rows"] == rows and result["orders"] == reference["hypothetical"]
    assert run(reader, "evaluate", original=True) == before
    return dict(
        case=key,
        bytes=[sent.stat().st_size, moved.stat().st_size],
        first=cut,
        rows=len(rows),
        commands=len(result["orders"]),
    )


def market_role_checks(install: Installed):
    folder = install.root / "market_roles"
    folder.mkdir()
    py, rs = clients(install)
    for cmd in (py, rs):
        for (name, primary, peer), (code, port) in failures():
            path = store(folder, "bad", source(name))
            error = edit(install, cmd, path, primary, peer)
            assert error == dict(error=code, port=port), (name, primary, peer, error)
    reports = []
    for i, (writer, reader) in enumerate(((py, rs), (rs, py))):
        paths = {name: round_trip(install, folder, writer, reader, name) for name in ROLES}
        with external(install, f"role{i}") as (profile, service):
            for name in WANT["commands"]:
                for swap in [False, True] if name == "pair" else [False]:
                    reports.append(
                        recover(
                            install,
                            folder,
                            profile,
                            service,
                            writer,
                            reader,
                            name,
                            *paths[name],
                            swap=swap,
                        )
                    )
    assert reports[:4] == reports[4:]
    emit(
        stage="market_roles",
        round_trips=2 * len(ROLES),
        refusals=2 * len(WANT["rejections"]),
        recoveries=reports,
        trade=False,
    )
