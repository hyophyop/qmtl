from pathlib import Path

import pytest

from scripts.check_design_drift import check_design_drift
from scripts.check_i18n_core_parity import check_i18n_core_parity
from scripts.design_versions import MANIFEST


@pytest.mark.parametrize("text", [
    None, "", 'time = "v1"\ntime = "v2"', "time = 2", 'time = " "',
    '"../time" = "v1"', '[nested]\ntime = "v1"',
])
def test_bad_revision_list_blocks_both_checks(tmp_path: Path, text: str | None) -> None:
    if text is not None:
        manifest = tmp_path / MANIFEST
        manifest.parent.mkdir()
        manifest.write_text(text, encoding="utf-8")

    code, message = check_design_drift(tmp_path)
    errors, _ = check_i18n_core_parity(tmp_path)

    assert code == 2
    assert str(MANIFEST) in message
    assert errors == [message]
