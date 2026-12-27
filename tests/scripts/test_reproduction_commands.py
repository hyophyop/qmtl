"""Check the shell syntax used to recover verification sources without running the guides."""

import re
from pathlib import Path


def test_git_show_delimits_revisions_before_a_path():
    # In zsh the colon in $revision:scripts/... starts a substitution modifier.
    root = Path(__file__).resolve().parents[2]
    ambiguous = re.compile(r'\s*git show "\$[A-Za-z_]\w*:')
    for path in sorted((root / "docs").glob("*/verification/*.md")):
        for number, line in enumerate(path.read_text().splitlines(), 1):
            assert not ambiguous.match(line), f'{path}:{number}: use git show "${{revision}}:path"'
