"""Time summary projections in a disposable Rust checkout against four decoded replies."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .request_recovery_probe import client
from .run_progress_probe import prepare_run


def prepare(scratch, args):
    root = Path(__file__).resolve().parents[1]
    sdk = Path("rust/qmtl-sdk")
    shutil.copytree(root / sdk, scratch / sdk, ignore=shutil.ignore_patterns("target"))
    session = scratch / sdk / "src/session"
    with session.with_suffix(".rs").open("a") as module:
        module.write("\n#[cfg(test)]\nmod summary_cost;\n")
    shutil.copyfile(root / "scripts/summary_cost.rs", session / "summary_cost.rs")
    for label in ("previous", "initial", "checked"):
        source = getattr(args, label) / sdk / "src/session/first_result.rs"
        shutil.copyfile(source, session / f"summary_{label}.rs")
    # Hold the interval implementation fixed to isolate the first quote search.
    checked = (session / "summary_checked.rs").read_text()
    query = 'else if row["event"]["type"] == "quote"'
    assert checked.count(query) == 1
    quote = checked.replace(query, 'else if seen.quote.is_none() && row["event"]["type"] == "quote"')
    (session / "summary_quote.rs").write_text(quote)
    return scratch / sdk


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("tools", "previous", "initial", "checked"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Keep assertions enabled.")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        cwd = prepare(folder, args)
        with client(args.tools.resolve()) as session:
            inputs = []
            for name in ("amount", "pair", "window", "review"):
                held = prepare_run(session, name)
                reply = session._target.channel.call(dict(op="lookup", run=held.run))
                inputs.append(dict(case=name, progress=reply["progress"], summary=reply["summary"]))
        (folder / "payloads").write_text(json.dumps(inputs))
        subprocess.run(
            ["cargo", "test", "--release", "--locked", "--lib", "summary_cost_on_fixed_replies"],
            cwd=cwd, env=dict(os.environ, QMTL_SUMMARY_INPUT=tmp), stdout=sys.stderr, check=True,
        )
        print((folder / "costs.jsonl").read_text(), end="")


if __name__ == "__main__":
    main()
