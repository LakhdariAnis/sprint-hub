"""A step and a chat keep the Claude account of their chat (1706); the project keeps its own."""

import asyncio
from pathlib import Path

from fastapi.testclient import TestClient

from hubd import chatlog, vault
from hubd.api import create_app
from hubd.daemon import Hub
from hubd.model import State
from hubd.runners.fake import FakeChat, FakeRunner

SESSION = "7b1e…a04"  # 103's run, `done` in the fixture


def test_a_moved_step_runs_in_its_own_account(vault: Path, hub: Hub) -> None:
    (vault / "demo-repo" / "sprint" / "103-ui.md").write_text("# Step 103\n\n## Tasks\n- Show it\n")
    hub.runner.ended.add(SESSION)
    entry = hub.entry("demo", "103")
    assert hub.step_json(entry)["account"] == "claude"
    entry.step.account = "backup"
    asyncio.run(hub.reopen("demo", "103"))
    assert hub.runner.accounts == {SESSION: "backup"}
    assert hub.step_json(entry)["account"] == "backup"
    assert hub.index.projects["demo"].account == "claude"
    assert [u["account"] for u in hub.usage_view() if u["used"]] == ["claude", "backup"]
    entry.step.state = State.approved
    assert [u["account"] for u in hub.usage_view() if u["used"]] == ["claude"]


def test_move_chat_changes_every_line_of_the_chat_and_nothing_else(tmp_path: Path) -> None:
    path = tmp_path / "103.md"
    text = (
        "---\nstep: '103'\ntitle: Show it # the list\nstate: done\nby: claude\n---\n\n## Runs\n"
        "- 2026-10-15 22:10 · sonnet · session old · 42 min · task all\n"
        "- 2026-10-15 23:10 · sonnet · session older · 2 min · task all\n"
        "- 2026-10-16 22:10 · sonnet · session old · 3 min · task all\n\n"
        "## RAM\n- 2026-10-15 22:10 · session old · peak 1.23 GB\n\n"
        "## Review\nverdict:\ncomment: session old\n"
    )
    path.write_text(text)
    vault.move_chat(path, "old", "new", "personal")
    step = vault._load_step(path)
    assert step.account == "personal"
    assert [r.session for r in step.runs] == ["new", "older", "new"]
    assert step.runs[0].peak == 1.23
    now = path.read_text()
    assert now.replace("session new", "session old").replace("account: personal\n", "") == text


def test_a_chat_stays_in_the_account_it_started_in(vault: Path, hub: Hub) -> None:
    new = {"model": "haiku", "effort": "low", "project": "demo"}
    c = TestClient(create_app(hub, chat=lambda on: FakeChat(on, delay=0)))
    chat = c.post("/chats", json=new).json()["id"]
    c.post(f"/chats/{chat}/message", json={"text": "hi"})
    c.patch("/projects/demo", json={"account": "personal"})
    c.post("/chats", json=new)
    chats = c.app.state.chats  # type: ignore[attr-defined]
    assert chats.runner.accounts == ["claude", "personal"]
    assert [x["account"] for x in c.get("/chats").json()] == ["claude"]
    [entry] = chatlog.load(chatlog.path_of(vault, "demo"))
    assert entry.account == "claude"

    again = Hub(vault, lambda ended: FakeRunner(ended, delay=0), hub.notifier)
    with TestClient(create_app(again, chat=lambda on: FakeChat(on, delay=0))) as c:
        c.post(f"/chats/{chat}/message", json={"text": "hi"})
        assert c.app.state.chats.runner.accounts == ["claude"]  # type: ignore[attr-defined]


def test_the_accounts_of_the_chats_are_in_use_too(vault: Path, hub: Hub) -> None:
    c = TestClient(create_app(hub, chat=lambda on: FakeChat(on, delay=0)))
    chat = c.post("/chats", json={"model": "haiku", "effort": "low"}).json()["id"]
    c.app.state.chats.chats[chat].account = "personal"  # type: ignore[attr-defined]
    assert [u["account"] for u in c.get("/usage").json() if u["used"]] == ["claude", "personal"]


def test_an_entry_from_before_has_no_account_and_keeps_its_old_ids(tmp_path: Path) -> None:
    path = tmp_path / "chats.md"
    path.write_text(
        "# Chats\n\n## a\n- title: T\n- model: haiku\n- effort: low\n"
        "- created: 2026-12-01T10:00:00\n- used: 2026-12-01T10:00:00\n"
    )
    [entry] = chatlog.load(path)
    assert (entry.account, entry.was) == (None, None)
    entry.id, entry.was, entry.account = "b", "a", "backup"
    chatlog.save(path, entry)
    assert chatlog.load(path) == [entry]  # in the place of `a`, not beside it
