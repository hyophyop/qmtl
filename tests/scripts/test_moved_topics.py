"""Moved bookmarks must reach one authoritative topic in both locale trees."""

from pathlib import Path
from types import SimpleNamespace

from scripts.docs_redirects import MOVED_TOPICS, on_post_build


def test_old_paths_and_archive_scope(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[2]
    assert MOVED_TOPICS["guides/migration_nodeid_blake3"] == "architecture/computation"
    assert MOVED_TOPICS["architecture/core_loop_world_automation"] == "contracts/core_loop"
    assert MOVED_TOPICS["getting-started/workflow"] == "contracts/core_loop"
    for locale in ["ko", "en"]:
        docs = root / "docs" / locale
        site = tmp_path if locale == "ko" else tmp_path / locale
        site.mkdir(exist_ok=True)
        (site / "index.html").touch()
        for destination in set(MOVED_TOPICS.values()):
            assert (docs / (destination + ".md")).is_file() or (docs / destination / "README.md").is_file()
            (site / destination).mkdir(parents=True, exist_ok=True)
            (site / destination / "index.html").touch()
        for document in docs.rglob("*.md"):
            assert all(marker not in document.read_text() for marker in
                       ("](archive/", "](../archive/", "](icebox/", "](../design/icebox/"))
    on_post_build(SimpleNamespace(site_dir=str(tmp_path)))
    for site in [tmp_path, tmp_path / "en"]:
        for old, new in MOVED_TOPICS.items():
            redirect = site / old / "index.html"
            html = redirect.read_text()
            assert 'name="robots" content="noindex"' in html
            href = html.split('rel="canonical" href="')[1].split('"')[0]
            assert (redirect.parent / href).resolve() == (site / new).resolve()
