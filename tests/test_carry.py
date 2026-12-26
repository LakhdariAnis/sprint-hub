"""A chat goes on in another Claude account (1706). Claude is a script here, never the real one."""

import asyncio
import json
import os
from pathlib import Path

import pytest
from test_transcript_said import claude, line, me, read, texts

from hubd import carry, session
from hubd.carry import ClaudeFiles, NotMoved
from hubd.messages import MOVED
from hubd.transcript import read_claude

OLD, NEW = "0b1e5b7e-5b0c-4d57-9a54-1a5c8a2f0001", "0b1e5b7e-5b0c-4d57-9a54-1a5c8a2f0002"
SAID = me("the word is kiwi", cwd="{cwd}") + claude("Noted.")

# As Claude does it: it finds the chat in its own account's folder, named after where it runs.
FORK = """#!/bin/sh
echo "$PWD [$HUB_RUN] $*" >> {log}
here="$CLAUDE_CONFIG_DIR/projects/$(pwd | sed 's/[^A-Za-z0-9]/-/g')"
[ -f "$here/$3.jsonl" ] || {{ echo "No conversation found with session ID: $3"; exit 1; }}
cat "$here/$3.jsonl" > "$here/$6.jsonl"
{more}
"""


class Pc:
    """Two accounts, one chat of `claude`, and a `claude` on it."""

    def __init__(self, tmp: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.tmp, self.repo, self.log = tmp, tmp / "my_repo", tmp / "log"
        self.homes = {"claude": tmp / ".claude", "personal": tmp / ".claude-personal"}
        monkeypatch.setattr(session, "CONFIG_DIRS", {"personal": self.homes["personal"]})
        monkeypatch.setenv("HUB_RUN", "1706")
        self.repo.mkdir()
        self.slug = str(self.repo).replace("/", "-").replace("_", "-").replace(".", "-")
        self.old = self.write("claude", OLD, SAID.replace("{cwd}", str(self.repo)))
        self.noted: list[dict] = []
        self.does()

    def does(self, more: str = "echo ok") -> None:
        script = self.tmp / "claude"
        script.write_text(FORK.format(log=self.log, more=more))
        script.chmod(0o755)
        self.files = ClaudeFiles(lambda: self.homes, str(script))

    def at(self, account: str, chat: str) -> Path:
        return self.homes[account] / "projects" / self.slug / f"{chat}.jsonl"

    def write(self, account: str, chat: str, text: str) -> Path:
        path = self.at(account, chat)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def carry(self, model: str | None = "haiku") -> None:
        go = self.files.carry(OLD, NEW, "personal", self.repo, model, self.noted.append)
        asyncio.run(go)

    def there(self) -> list[str]:
        folder = self.at("personal", OLD).parent
        return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []


@pytest.fixture
def pc(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Pc:
    return Pc(tmp_path, monkeypatch)


def test_all_that_was_said_goes_and_the_old_account_keeps_its_chat(pc: Pc) -> None:
    before = pc.old.read_text()
    pc.carry()
    assert pc.at("personal", NEW).read_text() == before == pc.old.read_text()
    assert pc.there() == [f"{NEW}.jsonl"]  # the copy is gone
    args = f"--print --resume {OLD} --fork-session --session-id {NEW} --model haiku {MOVED}"
    assert pc.log.read_text() == f"{pc.repo} [] {args}\n"
    assert pc.files.find(NEW).account == "personal"


def test_a_file_that_was_there_comes_back(pc: Pc) -> None:
    pc.write("personal", OLD, "what that account had")
    os.utime(pc.at("personal", OLD), (1, 1))  # else it is the newest, and the one that goes on
    pc.carry()
    assert pc.at("personal", OLD).read_text() == "what that account had"
    assert pc.there() == [f"{OLD}.jsonl", f"{NEW}.jsonl"]
    assert "kiwi" in pc.at("personal", NEW).read_text()


@pytest.mark.parametrize("had", [False, True])
def test_a_failed_move_leaves_nothing(pc: Pc, had: bool) -> None:
    if had:
        pc.write("personal", OLD, "mine")
        os.utime(pc.at("personal", OLD), (1, 1))
    pc.does('mkdir -p "$here/$6/tool-results"\necho "You have hit your limit"\nexit 1')
    with pytest.raises(NotMoved, match="personal cannot go on with it: You have hit your limit"):
        pc.carry(None)
    assert pc.there() == ([f"{OLD}.jsonl"] if had else [])
    assert not had or pc.at("personal", OLD).read_text() == "mine"
    assert "kiwi" in pc.old.read_text()
    assert "--model" not in pc.log.read_text()


def test_claude_that_makes_no_chat_hangs_or_is_not_there(pc: Pc, monkeypatch) -> None:
    pc.does('rm "$here/$6.jsonl"')
    with pytest.raises(NotMoved, match="made no chat"):
        pc.carry()
    monkeypatch.setattr(carry, "TIMEOUT", 0.2)
    pc.does("exec sleep 30")
    with pytest.raises(NotMoved, match="did not answer"):
        pc.carry()
    pc.files.claude = str(pc.tmp / "none")
    with pytest.raises(NotMoved, match="did not start"):
        pc.carry()
    assert pc.there() == []


def test_hubd_ends_in_the_middle(pc: Pc) -> None:
    pc.write("personal", OLD, "mine")
    os.utime(pc.at("personal", OLD), (1, 1))
    pc.does("exec sleep 30")

    async def main() -> None:
        go = pc.files.carry(OLD, NEW, "personal", pc.repo, None, pc.noted.append)
        task = asyncio.create_task(go)
        while not pc.log.exists():
            await asyncio.sleep(0.01)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(main())
    assert pc.there() == [f"{OLD}.jsonl"] and pc.at("personal", OLD).read_text() == "mine"


@pytest.mark.parametrize("had", [False, True])
def test_undo_after_hubd_was_killed_at_any_moment(pc: Pc, had: bool, monkeypatch) -> None:
    """The next hubd has only the note."""
    if had:
        pc.write("personal", OLD, "mine")
        os.utime(pc.at("personal", OLD), (1, 1))
    left = [f"{OLD}.jsonl"] if had else []
    undo = ClaudeFiles.undo
    monkeypatch.setattr(ClaudeFiles, "undo", lambda *_, **__: None)  # killed: nobody cleans up
    pc.carry()
    monkeypatch.setattr(ClaudeFiles, "undo", undo)
    [noted] = pc.noted
    assert len(pc.there()) == len(left) + 2
    for _ in range(2):
        pc.files.undo(noted, keep=True)
        assert pc.there() == [*left, f"{NEW}.jsonl"]
    pc.files.undo(noted)
    assert pc.there() == left
    if had:  # killed right after the note: the file is still that account's own
        assert pc.at("personal", OLD).read_text() == "mine"
        pc.files.undo(noted)
        assert pc.at("personal", OLD).read_text() == "mine"


def test_what_the_file_says(pc: Pc) -> None:
    text = pc.old.read_text() + line("assistant", [], cwd="/gone")
    text += '{"type":"ai-title","aiTitle":"A fruit"}\nnot json "cwd"\n'
    message = {"model": "claude-haiku-4-5", "role": "assistant", "content": []}
    text += json.dumps({"type": "assistant", "cwd": "/x", "message": message}) + "\n"
    pc.old.write_text(text)
    found = pc.files.find(OLD)
    assert (found.account, found.folder, found.title) == ("claude", pc.repo, "A fruit")
    assert found.model == "claude-haiku-4-5"
    assert pc.files.find(NEW) is None


def test_a_folder_that_is_gone(pc: Pc) -> None:
    pc.repo.rmdir()
    with pytest.raises(NotMoved, match="not there any more"):
        pc.carry()
    other = pc.tmp / "other"
    other.mkdir()
    asyncio.run(pc.files.carry(OLD, NEW, "personal", other, None, pc.noted.append))
    assert pc.files.find(NEW) is not None  # Claude looks for it where it is started


def test_is_open(pc: Pc) -> None:
    assert not pc.files.is_open(OLD)
    folder = pc.homes["personal"] / "sessions"
    folder.mkdir(parents=True)
    (folder / "bad.json").write_text("{")
    for pid, open_ in ((os.getpid(), True), (2**22 + 1, False)):
        (folder / "1.json").write_text(json.dumps({"pid": pid, "sessionId": OLD}))
        assert pc.files.is_open(OLD) is open_


def test_the_short_message_is_not_shown(pc: Pc, tmp_path: Path) -> None:
    text = pc.old.read_text() + me(MOVED) + claude("ok") + me("which word?") + claude("kiwi")
    said = [("me", "the word is kiwi"), ("claude", "Noted."), ("me", "which word?")]
    assert texts(read(tmp_path / "s.jsonl", text)) == [*said, ("claude", "kiwi")]
    pc.old.write_text(text)
    turns = read_claude(OLD, pc.homes["claude"] / "projects")
    assert [t["text"] for t in turns] == ["the word is kiwi", "which word?"]
    # Moved, and nothing said since
    pc.old.write_text(me(MOVED) + claude("ok"))
    assert read_claude(OLD, pc.homes["claude"] / "projects") is None
