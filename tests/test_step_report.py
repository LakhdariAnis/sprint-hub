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
