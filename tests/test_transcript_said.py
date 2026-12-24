"""`Said`: what Claude and Anis wrote in a session file that grows, for the phone."""

import json
import os
from datetime import datetime
from pathlib import Path

import pytest

from hubd.runners.base import CHANGES, GO_ON
from hubd.transcript import LONGEST, Said

AT = "2026-12-22T13:29:12.345Z"
FIXTURE = Path(__file__).parent / "fixtures" / "session" / "chat.jsonl"


def line(kind: str, content: object, **more: object) -> str:
    message = {"type": kind, "timestamp": AT, "message": {"role": kind, "content": content}}
    return json.dumps(message | more, separators=(",", ":"), ensure_ascii=False) + "\n"


def claude(text: str) -> str:
    return line("assistant", [{"type": "text", "text": text}])


def me(text: str, **more: object) -> str:
    return line("user", text, **more)


def tool(name: str, **given: object) -> str:
    return line("assistant", [{"type": "tool_use", "id": "t", "name": name, "input": given}])


def result(text: str) -> str:
    return line("user", [{"type": "tool_result", "tool_use_id": "t", "content": text}])


def read(path: Path, text: str, keep: int = 50) -> Said:
    path.write_text(text)
    said = Said(path, keep)
    said.read()
    return said


def texts(said: Said) -> list[tuple[str, str]]:
    return [(m["from"], m["text"]) for m in said.messages]


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "s.jsonl"


def test_the_fixture() -> None:
    said = Said(FIXTURE, 50)
    said.read()
    assert said.known
    assert texts(said) == [
        ("me", "what files are here?"),
        ("claude", "Let me look."),
        ("claude", "One file: README.md. It says hello."),  # reading a file is no line
        ("me", "what did I ask first?"),
        ("claude", "You asked what files are here."),
    ]


def test_work_is_one_line_that_counts_on(path: Path) -> None:
    text = claude("Start.") + tool("Bash", command="ls") + result("x") + tool("Read", file_path="a")
    said = read(path, text + tool("Edit", file_path="a.py") + tool("Edit", file_path="a.py"))
    assert texts(said) == [("claude", "Start."), ("work", "1 command, 1 file changed")]
    with path.open("a") as f:
        f.write(tool("Bash", command="ls") + tool("Write", file_path="b.py"))
        f.write(tool("NotebookEdit", notebook_path="c.ipynb") + claude("Done."))
        f.write(tool("Bash", command="ls"))
    said.read()
    assert texts(said) == [
        ("claude", "Start."),
        ("work", "2 commands, 3 files changed"),
        ("claude", "Done."),
        ("work", "1 command"),
    ]


def test_no_tool_output_and_no_command_text(path: Path) -> None:
    secret = "KEY=hunter2"
    said = read(
        path,
        me(f"<command-message>sprint-1</command-message>\n<command-args>{secret}</command-args>")
        + line("user", [{"type": "text", "text": secret}], isMeta=True)
        + tool("Bash", command=f"export {secret}")
        + result(secret)
        + result(secret).replace('"type":"tool_result"', '"type": "tool_result"')
        + tool("Write", file_path=".env", content=secret)
        + me(f"<bash-stdout>{secret}</bash-stdout>")
        + me(f"<task-notification>{secret}</task-notification>")
        + me(secret, origin={"kind": "task-notification"})
        + me(secret, isCompactSummary=True)
        + line("assistant", [{"type": "text", "text": secret}], isSidechain=True)
        + line("assistant", [{"type": "thinking", "thinking": secret}])
        + me(GO_ON.format(step="1"))
        + me("[Request interrupted by user for tool use]")
        + me(f"Go on<system-reminder>{secret}</system-reminder>"),
    )
    assert secret not in json.dumps(list(said.messages))
    assert texts(said) == [("work", "1 command, 1 file changed"), ("me", "Go on")]


def test_the_review_comment_in_the_command_is_from_anis(path: Path) -> None:
    args = f"Work on branch step/1. {CHANGES}make it blue"
    said = read(path, me(f"<command-name>/s</command-name>\n<command-args>{args}</command-args>"))
    assert texts(said) == [("me", "make it blue")]


def test_a_message_typed_while_claude_works_and_a_question_of_claude(path: Path) -> None:
    typed = {"type": "queued_command", "commandMode": "prompt", "prompt": "also b"}
    other = typed | {"prompt": "no", "origin": {"kind": "peer"}}
    said = read(
        path,
        "".join(
            json.dumps({"type": "attachment", "timestamp": AT, "attachment": a}) + "\n"
            for a in (typed | {"origin": {"kind": "human"}}, other, {"type": "skill_listing"})
        )
        + tool("AskUserQuestion", questions=[{"question": "A?"}, {"question": "B?"}]),
    )
    assert texts(said) == [("me", "also b"), ("claude", "A?\n\nB?")]


def test_a_growing_file_is_read_on_from_where_it_was(path: Path) -> None:
    said = read(path, claude("One"))
    offset = said.offset
    half = claude("Two, ü").encode()
    with path.open("ab") as f:
        f.write(half[:-9])  # Claude is writing this line
    said.read()
    assert texts(said) == [("claude", "One")]
    assert said.offset == offset
    with path.open("ab") as f:
        f.write(half[-9:])
    said.read()
    said.read()
    assert texts(said) == [("claude", "One"), ("claude", "Two, ü")]


@pytest.mark.parametrize("other", [claude("A"), claude("Another one, longer than the first")])
def test_another_file_in_its_place_is_read_from_the_start(path: Path, other: str) -> None:
    said = read(path, claude("The first"))
    new = path.with_suffix(".new")
    new.write_text(other)
    os.replace(new, path)
    said.read()
    assert len(said.messages) == 1
    assert said.messages[0]["text"].startswith("A")


def test_a_broken_line_keeps_the_rest(path: Path) -> None:
    broken = '{"type":"user"}\n[1]\n"x"\n{\n\x00\n{"type":"user","message":{"content":5}}\n'
    said = read(path, claude("One") + broken + claude("Two"))
    assert texts(said) == [("claude", "One"), ("claude", "Two")]
    assert not read(path, '{"type":"user"}\nnot json\n').known


def test_the_last_ones_and_a_long_one(path: Path) -> None:
    said = read(path, claude("1") + claude("2") + claude("3"), keep=3)
    assert not said.cut
    said = read(path, claude("1") + claude("2") + claude("3") + claude("x" * 99_999), keep=3)
    assert said.cut
    assert [len(m["text"]) for m in said.messages] == [1, 1, LONGEST]
    assert said.messages[-1]["text"].endswith("…")


def test_the_moment(path: Path) -> None:
    odd = claude("b").replace(AT, "yesterday")
    first, second = read(path, claude("a") + odd).messages
    assert datetime.fromisoformat(first["at"]) == datetime.fromisoformat("2026-12-22T13:29:12Z")
    assert second["at"] is None
