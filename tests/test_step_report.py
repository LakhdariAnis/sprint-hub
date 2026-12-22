import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from hubd import step_report
from hubd.api import create_app
from hubd.daemon import Hub

REPORTS = Path("projects") / "demo" / "reports"


def test_the_rules_name_the_absolute_folder(vault: Path) -> None:
    where = step_report.folder(vault, "demo", "104")
    text = step_report.rules(where, "104")
    assert where.is_absolute() and where == vault / REPORTS / "104"
    assert step_report.folder_in(text) == where
    assert "# 104 — <title>" in text and "## Needs from you" in text
    assert step_report.folder_in("no rules here") is None


def test_a_reopened_chat_gets_the_rules_too(hub: Hub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hub.runner, "running", lambda session: False)

    asyncio.run(hub.reopen("demo", "103"))
    [rules] = hub.runner.rules.values()
    assert step_report.folder_in(rules) == hub.vault / REPORTS / "103"


def finished(hub: Hub, step_id: str = "104") -> Path:
    """The report folder of a step whose fake run started and ended."""

    async def main() -> None:
        await hub.start("demo", step_id)
        await asyncio.gather(*hub.runner.tasks.values())

    asyncio.run(main())
    return step_report.folder(hub.vault, "demo", step_id)


def test_the_fake_run_leaves_a_report_with_its_media(hub: Hub) -> None:
    folder = finished(hub)
    assert sorted(p.name for p in folder.iterdir()) == ["1.png", "demo.webm", "report.md"]
    text = (folder / "report.md").read_text()
    assert text.startswith("# 104 — ") and "](1.png)" in text and "](demo.webm)" in text


def test_the_report_falls_back_in_order(hub: Hub) -> None:
    sprint = hub.vault / "demo-repo" / "sprint"
    entry = "## 2026-12-01 — Step 104 built\n\n- Built: {}.\n\n## 2026-11-30 — Step 103 built\n"

    def write(path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    with TestClient(create_app(hub)) as client:

        def got() -> tuple[str, str]:
            body = client.get("/steps/demo/104/report").json()
            return body["source"], body["text"]

        assert client.get("/steps/demo/104/report").status_code == 404
        assert client.get("/steps/demo/999/report").status_code == 404
        # The weakest first: each next file wins over the ones before it.
        write(sprint / "archive" / "PROGRESS-old.md", entry.format("long ago"))
        assert got() == ("PROGRESS", "## 2026-12-01 — Step 104 built\n\n- Built: long ago.")
        write(sprint / "PROGRESS.md", entry.format("now"))
        assert got()[1].endswith("now.")
        assert client.get("/steps/demo/104/report").json()["at"] == "2026-12-01"
        write(sprint / "archive" / "sprint-1" / "reports" / "104.md", "archived")
        assert got() == ("sprint/reports", "archived")
        write(sprint / "reports" / "104.md", "live")
        assert got() == ("sprint/reports", "live")
        write(hub.vault / REPORTS / "104" / "report.md", "the report")
        assert got() == ("report", "the report")


def test_the_report_lists_its_media(hub: Hub) -> None:
    folder = finished(hub)
    (folder / "notes.txt").write_text("not media")
    moved = hub.vault / "demo-repo" / "sprint" / "archive" / "sprint-1" / "media" / "104"
    moved.mkdir(parents=True)
    (moved / "old.mp4").write_bytes(b"x")
    (moved / "demo.webm").write_bytes(b"x")  # also in the vault: that one is served
    with TestClient(create_app(hub)) as client:
        body = client.get("/steps/demo/104/report").json()
    assert body["source"] == "report" and body["at"].startswith("20")
    assert body["media"] == [
        {"name": "1.png", "note": None},
        {"name": "demo.webm", "note": None},
        {"name": "old.mp4", "note": "on the laptop only"},
    ]
