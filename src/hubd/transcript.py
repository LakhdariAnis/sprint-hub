"""Claude's session file read back: the turns of a chat hubd restarted, and what was said in a step
chat, for the phone.

The file is not documented (ROADMAP rule 4): this is nice-to-have only. Anything it does not
understand is skipped, and a file it cannot use gives None; the chat still resumes without them.
"""

import json
import logging
import os
import re
from collections import deque
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from hubd import pictures
from hubd.messages import MARK, MOVED, split
from hubd.runners.base import CHANGES, GO_ON
from hubd.runners.chat import PROJECTS, _result_text, _tool_input, tool_line, transcript_roots

log = logging.getLogger(__name__)

# chat id -> turns as `Chats` keeps them (`{"text", "events", "done"}`), or None: not readable.
Transcript = Callable[[str], list[dict[str, Any]] | None]


def no_transcript(chat_id: str) -> None:
    return None


def read_claude(chat_id: str, projects: Path = PROJECTS) -> list[dict[str, Any]] | None:
    """`~/.claude/projects/<folder>/<chat id>.jsonl`; the folder is named after the chat's cwd."""
    try:
        path = next(
            (p for r in transcript_roots(projects) for p in r.glob(f"*/{chat_id}.jsonl")), None
        )
        lines = path.read_text(errors="replace").splitlines() if path else []
    except OSError as exc:
        log.warning("chat %s: session file not read (%s)", chat_id, exc)
        return None
    turns: list[dict[str, Any]] = []
    for line in lines:
        try:
            message = json.loads(line)
            if message["type"] in ("user", "assistant") and not message.get("isSidechain"):
                _take(turns, message)
        except (ValueError, KeyError, TypeError, AttributeError):
            continue  # one bad line does not lose the rest
    return [t for t in turns if t["text"] != MOVED] or None


def _take(turns: list[dict[str, Any]], message: dict[str, Any]) -> None:
    role, content = message["type"], message["message"]["content"]
    cwd = Path(message["cwd"]) if isinstance(message.get("cwd"), str) else None
    blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content
    for block in blocks:
        kind = block["type"]
        events = turns[-1]["events"] if turns else None
        if role == "user" and kind == "text":  # what Anis sent: a new turn
            text, paths = split(block["text"])
            more = {"pictures": [pictures.url(p) for p in paths]} if paths else {}
            turns.append({"text": text, "events": [], "done": True} | more)
        elif events is None or message.get("isMeta"):
            continue  # an answer with no question before it
        elif kind == "text" and role == "assistant":
            if events and events[-1]["kind"] == "text":
                events[-1]["text"] += block["text"]
            else:
                events.append({"kind": "text", "text": block["text"]})
        elif kind == "tool_use":
            given = block.get("input")
            events.append(
                {
                    "kind": "tool",
                    "tool_id": block["id"],
                    "name": block["name"],
                    "line": tool_line(block["name"], given, cwd),
                    "input": _tool_input(given),
                }
            )
        elif kind == "tool_result":
            text = _result_text(block.get("content"))
            error = bool(block.get("is_error"))
            events.append(
                {
                    "kind": "tool_result",
                    "tool_id": block["tool_use_id"],
                    "text": text,
                    "error": error,
                }
            )


EDITS = ("Edit", "MultiEdit", "Write", "NotebookEdit")
LONGEST = 16_000  # characters of one message
# Claude Code's own lines among the user's: `<command-message>`, `<bash-stdout>`, an interrupt...
_NOT_SAID = re.compile(r"\s*(<[a-z]+(-[a-z]+)+[ >]|\[Request interrupted by user)")
_REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
_OURS = (MARK, GO_ON.partition("{")[0])  # hubd wrote it, and has Anis's messages itself
_ASKED = re.compile(rf"<command-args>.*?{re.escape(CHANGES)}(.*)</command-args>", re.S)


class Said:
    """What Claude and Anis wrote in a session file that grows, the last `keep` messages.

    What Claude did in between is one line of counts. Tool output is never read: it can hold
    secrets.
    """

    def __init__(self, path: Path, keep: int) -> None:
        self.path, self.keep = path, keep
        self._restart(None)

    def _restart(self, inode: int | None) -> None:
        self.inode, self.offset = inode, 0
        self.messages: deque[dict[str, Any]] = deque(maxlen=self.keep)
        self.cut = False  # older messages were left out
        self.known = False  # a line was understood: the file has the shape hubd knows
        self.moved = False  # what comes now answers the short message of a move
        self.commands, self.files = 0, set[str]()  # of the last message, when that is `work`
        # Claude's last message: its id, its text and the input of each tool it calls. The file has
        # one line for each part of it.
        self.last: tuple[str | None, str, list[dict]] = (None, "", [])

    def why(self, tool_input: dict[str, Any]) -> str | None:
        """What Claude wrote in the message that makes this tool call, its last one."""
        _, text, calls = self.last
        return text if tool_input in calls else None

    def read(self) -> None:
        """Take the lines that are new since the last call. OSError: the file cannot be read."""
        with self.path.open("rb") as f:
            info = os.fstat(f.fileno())
            if info.st_ino != self.inode or info.st_size < self.offset:
                self._restart(info.st_ino)  # another file, or it was written anew
            f.seek(self.offset)
            for line in f:
                if not line.endswith(b"\n"):
                    break  # Claude is writing it: next time
                self.offset += len(line)
                # Tool output, up to megabytes a line. In a text the quotes would be `\"`.
                if b'"type":"tool_result"' in line:
                    continue
                try:
                    self._take(json.loads(line))
                except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
                    continue  # one bad line does not lose the rest

    def _take(self, line: dict[str, Any]) -> None:
        kind, at = line["type"], line.get("timestamp")
        if kind == "attachment" and line["attachment"].get("commandMode") == "prompt":
            line = line["attachment"]  # what Anis typed while Claude worked
            kind, content = "user", line["prompt"]
        elif kind in ("user", "assistant"):
            content = line["message"]["content"]
            self.known = True
        else:
            return
        if line.get("isSidechain") or line.get("isMeta") or line.get("isCompactSummary"):
            return  # a subagent, the text of a command, a summary
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content
        text = "".join(b["text"] for b in blocks if b["type"] == "text")
        if kind == "user":
            self._me(line, text, at)
            return
        if self.moved:
            return
        message = line["message"].get("id")
        before = self.last if message and message == self.last[0] else (message, "", [])
        calls = [b.get("input") for b in blocks if b["type"] == "tool_use"]
        self.last = message, before[1] + text, before[2] + calls
        if text != "No response requested.":  # Claude Code writes that one itself
            self._add("claude", text, at)
        for block in blocks:
            if block["type"] == "tool_use":
                self._work(block["name"], block.get("input") or {}, at)

    def _me(self, line: dict[str, Any], text: str, at: Any) -> None:
        self.moved = text == MOVED
        if self.moved:
            return
        if (line.get("origin") or {}).get("kind", "human") != "human":
            return  # a background command that ended, another agent
        if asked := _ASKED.search(text):
            text = asked[1]  # the review comment, in the command of a new chat
        elif _NOT_SAID.match(text) or text.startswith(_OURS):
            return
        text, paths = split(_REMINDER.sub("", text).strip())
        self._add("me", text, at, len(paths))

    def _work(self, tool: str, given: dict[str, Any], at: Any) -> None:
        if tool == "AskUserQuestion":  # Claude waits for the answer: what it asks is text too
            self._add("claude", "\n\n".join(q["question"] for q in given["questions"]), at)
        if tool != "Bash" and tool not in EDITS:
            return
        if self.messages and self.messages[-1]["from"] == "work":
            self.messages.pop()
        else:
            self.commands, self.files = 0, set()
        if tool == "Bash":
            self.commands += 1
        else:
            self.files.add(str(given.get("file_path") or given.get("notebook_path")))
        parts = [
            f"{n} {what}{'' if n == 1 else 's'}{after}"
            for n, what, after in (
                (self.commands, "command", ""),
                (len(self.files), "file", " changed"),
            )
            if n
        ]
        self._add("work", ", ".join(parts), at)

    def _add(self, who: str, text: str, at: Any, pictures: int = 0) -> None:
        if not (text := text.strip()) and not pictures:
            return
        if len(text) > LONGEST:
            text = text[: LONGEST - 1] + "…"
        self.cut |= len(self.messages) == self.keep
        message = {"from": who, "at": _moment(at), "text": text, "action": None}
        self.messages.append(message | {"pictures": pictures})


def _moment(at: Any) -> str | None:
    try:
        return datetime.fromisoformat(at).astimezone().isoformat(timespec="seconds")
    except (TypeError, ValueError, OverflowError):
        return None
