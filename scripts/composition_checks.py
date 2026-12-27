"""Pass exported graphs through the other installed SDK and restart the owning DAG."""

import json
import shutil

from .sdk_conformance import FIXTURES, ROOT, Installed, control, emit, external


def composition_checks(install: Installed):
    contract = json.loads((FIXTURES / "composition.json").read_text())
    want = contract["expected"]
    named = json.loads((FIXTURES / "named_inputs.json").read_text())["expected"]
    shutil.copy2(ROOT / "examples/python/composition.py", install.root / "compose.py")
    py = [install.tools / "python", "compose.py"]
    rs = [install.tools / "qmtl-composition"]
    files = []
    graphs = set()
    with external(install, "compose") as (profile, path):
        for i, (writer, reader) in enumerate(((py, rs), (rs, py))):
            key = f"handoff{i}"
            folder = install.root / key
            folder.mkdir()

            def invoke(cmd, action, label):
                return install.invoke([*cmd, profile, action, folder, label])

            assert invoke(writer, "write", key) == {"saved": 3}
            files.append([(folder / n).read_bytes() for n in ("maker", "maker30", "confirmed")])
            assert json.loads(files[-1][1]) == contract["input"]["strategy"]
            first_named = invoke(reader, "named", f"ports{i}")
            assert first_named == invoke(writer, "named", f"ports{i}")
            assert first_named["signals"] == named["signals"]
            assert first_named["gap"] == named["gap"] and first_named["hypothetical"] == []
            expected = invoke(reader, "evaluate", f"base{i}")
            control(path, "hold_stage", service="dag", stage="first_transition")
            earlier = invoke(reader, "pause", key)
            assert earlier["key"] == key
            initial = earlier["result"]
            assert len(initial["rows"]) == 1 and initial["orders"] == []
            first = initial["rows"][0]
            assert first["event"]["seq"] == 41 and first["private"] == {
                "version": 1,
                "values": {"previous": True},
            }
            control(path, "crash", service="dag")
            control(path, "start", service="dag")
            later = invoke(writer, "recover", key)
            assert later["key"] == key and earlier["run"] == later["run"]
            again = invoke(reader, "recover", key)
            assert later == again
            graphs.update(x["graph"] for x in (expected, earlier, later))
            ref = expected["result"]
            final = later["result"]
            rows = final["rows"]
            assert rows == ref["rows"] and first == rows[0]
            assert [[x["intent"], x["private"]["values"]["previous"]] for x in rows] == want[
                "confirmed"
            ]
            assert [x["private"]["version"] for x in rows] == want["versions"]
            assert [x["event"]["seq"] for x in rows if x["intent"] == "bid"] == [42, 45]
            assert final["snapshot"] == ref["snapshot"]
            assert final["orders"] == ref["hypothetical"] and len(final["orders"]) == 2
            assert final["hypothetical"] == ref["orders"] == []
            assert not final["trading"] and final["complete"]
    assert len(graphs) == 1 and files[0] == files[1]
    emit(
        stage="composition",
        graph=graphs.pop(),
        exchanges=len(files),
        named_retries=len(files),
        conflicts=4 * len(files),
        bytes=[len(x) for x in files[0]],
        votes=[42, 45],
        versions=want["versions"],
        recorded=2,
        trade=False,
    )
