import shutil
from pathlib import Path

import pytest

from hubd import report_page

pandoc = pytest.mark.skipif(shutil.which("pandoc") is None, reason="needs pandoc")


@pandoc
def test_pictures_get_captions_and_videos_play(tmp_path: Path) -> None:
    text = "# T\n\n![The list](1.png)\n![The move](demo.mp4)\n"
    page = report_page.render(text, tmp_path, "demo 01 · report")
    assert f'<base href="{tmp_path.as_uri()}/">' in page
    assert "<title>demo 01 · report</title>" in page
    assert "<figcaption>The list</figcaption>" in page
    assert '<video src="demo.mp4"' in page


@pandoc
def test_no_script_and_no_raw_html_of_the_markdown(tmp_path: Path) -> None:
    text = (
        '<meta http-equiv="refresh" content="0;url=https://example.org">\n\n'
        "a <script>alert(1)</script> b\n"
    )
    page = report_page.render(text, tmp_path, "t")
    body = page.split("<main>")[1]
    assert "<script" not in body and "<meta" not in body
    assert "default-src 'none'" in page and "script-src" not in page


@pandoc
def test_colours_come_from_the_theme(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    toml = tmp_path / "colors.toml"
    toml.write_text('mode = "light"\nbackground = "#ffffff"\naccent = "red; }"\n')
    monkeypatch.setattr(report_page, "THEME", toml)
    page = report_page.render("x", tmp_path, "t")
    assert "color-scheme: light;--bg: #ffffff;" in page
    assert "--ac: #7fbbb3;" in page  # not a colour: the default


def test_without_pandoc_one_line(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(report_page.shutil, "which", lambda exe: None)
    with pytest.raises(OSError, match="pandoc is not installed"):
        report_page.render("x", tmp_path, "t")
