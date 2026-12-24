"""What a chat may do without Anis, and what his permission card shows (607). All rules live here.

Claude asks hubd through `--permission-prompt-tool` only for calls its permission mode would
prompt for: reads inside the chat's folder and the read-only commands never reach hubd.
https://code.claude.com/docs/en/cli-reference, https://code.claude.com/docs/en/headless
(checked 2026-11-11).
"""

import asyncio
import hashlib
import json
import shlex
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# `default` asks for every edit and command. Never `bypassPermissions`, `acceptEdits`, `auto` or
# `--dangerously-skip-permissions`: test_permits.py checks the flags.
MODE = "default"
COMMANDS = ("Bash", "PowerShell")  # tools that run code: never in a scratch chat
# `Edit(path)` rules cover every built-in tool that writes a file.
# https://code.claude.com/docs/en/agent-sdk/permissions#path-patterns-in-rules (checked 2026-11-11)
FILES = ("Edit", "Write", "MultiEdit", "NotebookEdit")
# graphify commands that only read a graph: a project chat runs them with no card (657).
GRAPH_READS = ("query", "path", "affected", "explain")
DIFF_LINES = 12  # lines of a card's diff
ASK_WAIT = 10 * 60  # seconds a card waits for Anis, then the call is denied
PHONE_MAX = 30_000  # bytes of a call in a chat file of the phone; a longer one is not sent at all
PHONE_ASKS = 2  # of them in one file, which has 100 KB; the next ones come when these are answered
WHY = 600  # characters
GONE = 10.0  # seconds: a hook that did not ask again is gone, and its question with it
OVER = "this question does not wait any more"
DENIED = "Anis denied this call. Do not retry it; ask him or go on without it."


def flags(scratch: bool) -> list[str]:
    """Permission flags of a `claude -p` chat. A scratch chat does not even see the commands."""
    args = ["--permission-mode", MODE]
    return args + (["--disallowedTools", ",".join(COMMANDS)] if scratch else [])


def path_of(tool_input: dict[str, Any]) -> str | None:
    value = tool_input.get("file_path") or tool_input.get("notebook_path")
    return value if isinstance(value, str) else None


def inside(path: str, folder: Path) -> bool:
    target = (folder / Path(path).expanduser()).resolve()
    return target.is_relative_to(folder.resolve())


def refuse(tool: str, tool_input: dict[str, Any], cwd: Path, scratch: bool) -> str | None:
    """The deny message for a call no card may allow, else None (Anis decides)."""
    if not scratch:
        return None
    if tool in COMMANDS:
        return "A chat with no project never runs commands. Ask Anis to open it on a project."
    path = path_of(tool_input)
    if tool in FILES and (path is None or not inside(path, cwd)):
        return f"A chat with no project only writes inside {cwd}."
    return None


def graph_read(tool: str, tool_input: dict[str, Any], graph: Path | None) -> bool:
    """Is this Bash call one plain `graphify query|path|affected|explain … --graph <graph>`?

    Nothing the shell would read as more than one command, a redirect or an expansion passes.
    """
    command = tool_input.get("command")
    if tool != "Bash" or graph is None or not isinstance(command, str):
        return False
    if any(c in command for c in "$`\\\n\r"):
        return False
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        words = list(lexer)
    except ValueError:  # an open quote
        return False
    if any(w and set(w) <= set(lexer.punctuation_chars) for w in words):
        return False  # ; & | < > ( ) outside quotes
    if len(words) < 3 or words[0] != "graphify" or words[1] not in GRAPH_READS:
        return False
    given = [words[i + 1] for i, w in enumerate(words[:-1]) if w == "--graph"]
    if any(w.startswith("--graph=") for w in words) or words[-1] == "--graph":
        return False
    return given == [str(graph)]


def chat_wide(tool: str, tool_input: dict[str, Any], cwd: Path) -> bool:
    """Can "Allow for this chat" cover this call? File writes only inside the chat's folder."""
    path = path_of(tool_input)
    return tool not in FILES or (path is not None and inside(path, cwd))


def card(tool: str, tool_input: dict[str, Any]) -> dict[str, str | None]:
    """What the card shows: the command or file, and a short diff for a file write."""
    if isinstance(command := tool_input.get("command"), str):
        return {"target": command, "diff": None}
    if (path := path_of(tool_input)) is None:
        first = next((v for v in tool_input.values() if isinstance(v, str)), "")
        return {"target": first, "diff": None}
    edits = tool_input.get("edits") or [tool_input]  # MultiEdit holds a list of edits
    lines: list[str] = []
    for edit in edits:
        old, new = edit.get("old_string"), edit.get("new_string", edit.get("content"))
        lines += [f"- {line}" for line in (old or "").splitlines()]
        lines += [f"+ {line}" for line in (new or edit.get("new_source") or "").splitlines()]
    cut = len(lines) - DIFF_LINES
    lines = lines[:DIFF_LINES] + ([f"… {cut} more lines"] if cut > 0 else [])
    return {"target": path, "diff": "\n".join(lines) or None}


def call(tool: str, tool_input: dict[str, Any], folder: Path) -> str:
    """The exact call for the phone (docs/phone-format.md): it shows what is in this text, and its
    answer has the hash of it. ASCII only, so odd characters stay visible as escapes."""
    return json.dumps({"tool": tool, "input": tool_input, "folder": str(folder)})


def call_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def too_long(call: str) -> bool:
    """Never cut for the phone: Anis would allow what he did not see."""
    return len(json.dumps(call)) > PHONE_MAX


def question(chat: str, request: str, call: str, why: str | None, wide: bool) -> dict[str, Any]:
    """A question that waits, as the phone gets it (docs/phone-format.md)."""
    out = {"chat": chat, "request": request, "call": call, "hash": call_hash(call)}
    out |= {"wide": wide, "why": cut_why(why), "laptop": None}
    if too_long(call):
        asked = json.loads(call)
        text = (
            f"{asked['tool']} in {asked['folder']}: too long for the phone ({len(call)} characters)"
        )
        out |= {"call": None, "hash": None, "wide": False}
        out["laptop"] = f"{text}. You can only answer it on the laptop."
    return out


def cut_why(why: str | None) -> str | None:
    why = (why or "").strip()
    return (why if len(why) <= WHY else why[: WHY - 1] + "…") or None


def short(tool: str, tool_input: dict[str, Any]) -> str:
    """The popup's line: the tool and the file's name, or the command's first 40 characters."""
    target = str(card(tool, tool_input)["target"] or "")
    target = Path(target).name if path_of(tool_input) else " ".join(target.split())[:40]
    return f"{tool}: {target}"


@dataclass
class Asked:
    """A permission question of a step's Claude. It is on its terminal, and `hubd.hook` asks here
    every second whether Anis answered it on the phone."""

    session: str
    agent: str | None  # a subagent of it
    tool_input: dict[str, Any]
    call: str
    seen: float  # when the hook asked last
    answer: str | None = None  # Anis's: `allow` or `deny`
    over: bool = False  # the terminal was first: no answer counts any more
    ended: asyncio.Event = field(default_factory=asyncio.Event)  # the hook has it, or it is over


class RunPermits:
    """The questions of the step chats, in memory: after a restart the hook asks again. Only
    Anis's tap makes an answer. Without one the hook waits on, and so does the terminal."""

    def __init__(self, clock: Callable[[], float]):
        self.clock = clock
        self.asked: dict[str, Asked] = {}

    def ask(
        self,
        session: str,
        request: str,
        agent: str | None,
        tool: str,
        tool_input: dict[str, Any],
        folder: Path,
    ) -> tuple[Asked, bool]:
        """The question `request`, and whether it is a new one."""
        text, now = call(tool, tool_input, folder), self.clock()
        asked = self.asked.get(request)
        if asked and (asked.session, asked.agent, asked.call) == (session, agent, text):
            asked.seen = now
            return asked, False
        self.over(session, agent)  # Claude asks one thing after the other
        asked = self.asked[request] = Asked(session, agent, tool_input, text, now)
        return asked, True

    def over(self, session: str, agent: str | None, request: str | None = None) -> None:
        """This Claude goes on or stopped: what it asked, or only `request`, was answered in the
        terminal."""
        for r, a in self.asked.items():
            mine = (a.session, a.agent) == (session, agent) and request in (None, r)
            if mine and not a.ended.is_set():
                a.over = True
                a.ended.set()

    def end(self, session: str) -> None:
        for a in [a for a in self.asked.values() if a.session == session]:
            self.over(session, a.agent)

    def gone(self) -> set[str]:
        """Forget the questions whose hook does not ask any more. Returns the sessions of those
        that had no answer: the terminal said no, or Claude ended."""
        old = [a for a in self.asked.values() if self.clock() - a.seen >= GONE]
        self.asked = {r: a for r, a in self.asked.items() if a not in old}
        open_ = {a.session for a in old if not a.ended.is_set()}
        for a in old:
            a.over |= not a.ended.is_set()
            a.ended.set()
        return open_

    def waiting(self, session: str) -> dict[str, Asked]:
        """By its request, each question that Anis can still answer."""
        return {
            r: a
            for r, a in self.asked.items()
            if a.session == session and not (a.over or a.answer or self.clock() - a.seen >= GONE)
        }
