"""Step 811a: the client report's prompt, file and `edited` check."""

import asyncio
from pathlib import Path

import pytest

from hubd.client_report import Reports, path, prompt, read, write
from hubd.runners.chat import ChatEvent
from hubd.runners.fake import REPORT, FakeChat
from hubd.states import InvalidTransition

REVIEW = {
    "stat": " src/a.py | 3 +++\n 1 file changed, 3 insertions(+)\n",
    "steps": [
        {"step": "201", "title": "Login page", "state": "done", "hours": 0.5,
         "report": "## 2026-12-01 — Step 201 built\n\n- Built: login."},
        {"step": "202", "title": "Export to CSV", "state": "todo", "hours": None, "report": ""},
    ],
}  # fmt: skip


def test_client_report_prompt_has_the_steps_the_stat_and_the_rules() -> None:
    text = prompt("Acme", 2, REVIEW)
    assert "sprint 2 for Acme" in text and "src/a.py | 3 +++" in text
    assert "- Built: login." in text and "0.5 h" in text
    assert "never a step id" in text and "no hours" in text and "**Next:**" in text
    open_part = text.split("## Still open")[1].split("## Files")[0]
    assert "Export to CSV" in open_part and "Login page" not in open_part


def test_client_report_write_and_read_back_not_edited(tmp_path: Path) -> None:
    answer = "Sure, here it is.\n# Acme: sprint 3\n\nDone.\n"
    out = write(tmp_path, 3, answer, "2026-12-03T10:00:00+00:00", "opus", 0.02)
    assert out == path(tmp_path, 3) == tmp_path / "reports" / "sprint-3.md"
    got = read(out)
    assert got == {"text": "# Acme: sprint 3\n\nDone.", "written_at": "2026-12-03T10:00:00+00:00",
                   "edited": False, "model": "opus", "cost": 0.02}  # fmt: skip


def test_client_report_edited_after_a_hand_edit(tmp_path: Path) -> None:
    out = write(tmp_path, 3, "# Acme: sprint 3\n\nDone.\n", "2026-12-03T10:00:00+00:00", None, None)
    out.write_text(out.read_text().replace("Done.", "Done, and tested."))
    assert read(out)["edited"] is True
    out.write_text("---\nwritten: [broken\n---\n# Mine\n")
    assert read(out)["edited"] is True


def test_client_report_one_turn_with_fake_chat_writes_the_fixed_report(tmp_path: Path) -> None:
    events: list[dict] = []
    chat: list[FakeChat] = []

    def runner(on: ChatEvent) -> FakeChat:
        chat.append(FakeChat(on, delay=0))
        return chat[0]

    async def go() -> None:
        reports = Reports(runner, events.append)
        reports.start("demo", 2, tmp_path, tmp_path, "sonnet", "Acme", REVIEW)
        with pytest.raises(InvalidTransition, match="being written"):
            reports.start("demo", 2, tmp_path, tmp_path, "sonnet", "Acme", REVIEW)
        await reports.tasks["demo"]

    asyncio.run(go())
    out = path(tmp_path, 2)
    assert [e["type"] for e in events] == ["report_started", "report_done"]
    assert events[-1] == {"type": "report_done", "project": "demo", "sprint": 2,
                          "path": str(out), "cost_usd": 0.02}  # fmt: skip
    got = read(out)
    assert got["text"] == REPORT.strip() and got["cost"] == 0.02 and not got["edited"]
    assert chat[0].systems == [None] and chat[0].chats == set()  # opened once, closed after
