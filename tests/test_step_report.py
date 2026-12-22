import asyncio
from pathlib import Path

import pytest

from hubd import step_report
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
