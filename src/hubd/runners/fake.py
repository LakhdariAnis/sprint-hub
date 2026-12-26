"""A runner that behaves like Claude without Claude: ticks the checklist, then reports the end."""

import asyncio
import json
import re
import shutil
from asyncio import sleep
from datetime import UTC, datetime
from pathlib import Path

from hubd import accounts, fence, session, step_report
from hubd.client_report import HEAD as REPORT_HEAD
from hubd.explainer import HEAD
from hubd.files import report_folder_in
from hubd.model import Step
from hubd.runners.base import RATE_LIMIT, RunEnded
from hubd.runners.chat import ChatEvent, no_one, tool_line
from hubd.vault import split_sections


def fake_login(account: str, folder: Path, state: Path) -> None:
    """The files of a login with nothing real in them. `state`: where `.claude.json` goes."""
    if folder.is_dir():
        login = {"claudeAiOauth": {"accessToken": "demo"}}
        (folder / ".credentials.json").write_text(json.dumps(login))
        about = {"emailAddress": f"{account}@example.org", "organizationType": "claude_pro"}
        (state / ".claude.json").write_text(json.dumps({"oauthAccount": about}))


class FakeRunner:
    def __init__(self, run_ended: RunEnded, delay: float = 0.5, home: Path | None = None):
        """`home`: the demo's, where each account has a stand-in for its login."""
        self.run_ended, self.home = run_ended, home
        self.delay = delay
        self.tasks: dict[str, asyncio.Task[None]] = {}  # keeps runs alive; tests await them
        self.resumed: list[tuple[str, str]] = []  # (session_id, prompt) of each resume
        self.started: list[tuple[str, str]] = []  # (session_id, prompt) of each new chat
        self.focused: list[int] = []  # workspaces asked for; the fake never calls `hyprctl`
        self.ended: set[str] = set()  # sessions whose fake run ended: their chat can reopen
        self.rules: dict[str, str | None] = {}  # session -> the rules its last launch got
        self.bulk: set[str] = set()  # sessions started as a bulk run (803)
        self.asked: list[tuple[str, Path]] = []  # the logins asked for: account, folder
        self.lacks: dict[str, str] = {}  # what `missing` says of every account
        self.ram: dict[str, tuple[float, float]] = {}  # session -> the limits of its last launch
        self.closed: list[str] = []  # sessions whose terminal hubd closed
        self.accounts: dict[str, str] = {}  # session -> the account of its last launch
        self.errors: dict[str, str] = {}  # session -> the API error its last answer was

    def refusal(
        self, step_id: str, cwd: Path, fresh: bool, running: str | None, account: str = "claude"
    ) -> None:
        return None  # it only writes a progress file, so the demo can run steps side by side

    def missing(self, cwd: Path, account: str, session_id: str | None) -> dict[str, str]:
        if self.home and "login" in (found := accounts.missing(account, cwd, self.home)):
            return {"login": found["login"], **self.lacks}
        return dict(self.lacks)

    async def login(self, account: str, folder: Path) -> None:
        self.asked.append((account, folder))
        if self.home:
            state = folder if session.config_dir(account) else self.home
            later = asyncio.get_running_loop().call_later
            later(4 * self.delay, fake_login, account, folder, state)  # as if Anis did it

    def has_remote_control(self) -> bool:
        return True

    def running(self, session_id: str) -> bool:
        # The demo's `doing` steps show a run in progress; a fake run that ended is gone.
        return session_id not in self.ended

    def close(self, session_id: str) -> None:
        self.closed.append(session_id)
        if (task := self.tasks.get(session_id)) and not task.done():
            task.get_loop().call_soon_threadsafe(task.cancel)
        self.ended.add(session_id)

    def left(self, session_id: str) -> bool:
        return self.running(session_id)

    def api_error(self, session_id: str) -> str | None:
        return self.errors.get(session_id)

    async def focus(self, workspace: int) -> None:
        self.focused.append(workspace)

    async def start(
        self,
        step: Step,
        session_id: str,
        model: str,
        cwd: Path,
        prompt: str,
        workspace: int | None = None,
        account: str = "claude",
        remote: str | None = None,
        rules: str | None = None,
        bulk: bool = False,
        project: str = "",
        ram: tuple[float, float] = fence.RAM,
    ) -> None:
        self.started.append((session_id, prompt))
        self.rules[session_id] = rules
        self.accounts[session_id] = account
        self.ram[session_id] = ram
        if bulk:
            self.bulk.add(session_id)
        self.ended.discard(session_id)
        self.tasks[session_id] = asyncio.create_task(self._run(session_id, step, cwd))

    async def resume(
        self,
        step: Step,
        session_id: str,
        cwd: Path,
        prompt: str,
        workspace: int | None = None,
        account: str = "claude",
        remote: str | None = None,
        rules: str | None = None,
        bulk: bool = False,
        project: str = "",
        ram: tuple[float, float] = fence.RAM,
    ) -> None:
        self.resumed.append((session_id, prompt))
        (self.bulk.add if bulk else self.bulk.discard)(session_id)
        self.rules[session_id] = rules
        self.accounts[session_id] = account
        self.ram[session_id] = ram
        self.ended.discard(session_id)
        self.tasks[session_id] = asyncio.create_task(self._run(session_id, step, cwd))

    async def _run(self, session_id: str, step: Step, cwd: Path) -> None:
        step_id = step.step
        tasks = _spec_tasks(cwd, step_id)
        marks = [" "] * len(tasks)
        progress = cwd / "sprint" / "progress" / f"{step_id}.md"
        progress.parent.mkdir(parents=True, exist_ok=True)

        async def write() -> None:
            lines = [f"# Step {step_id}"] + [
                f"- [{m}] {t}" for m, t in zip(marks, tasks, strict=True)
            ]
            progress.write_text("\n".join(lines) + "\n")
            await sleep(self.delay)

        await write()
        for i in range(len(tasks)):
            marks[i] = "~"
            await write()
            marks[i] = "x"
            await write()
        if folder := step_report.folder_in(self.rules[session_id] or ""):
            _report(folder, step)
        self.ended.add(session_id)
        await self.run_ended(session_id, step_id)


MEDIA = Path(__file__).with_name("fake_report")  # one picture and one short video, webm: every
# browser plays it, Playwright's Chromium has no H.264


def _report(folder: Path, step: Step) -> None:
    """The report the rules ask for, with its media next to it."""
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("1.png", "demo.webm"):
        shutil.copyfile(MEDIA / name, folder / name)
    (folder / step_report.FILE).write_text(
        f"# {step.step} — {step.title}\n\nYou can walk the demo list row by row.\n\n"
        "## What changed\n- The selected row has a blue mark.\n\n"
        "## See it\n![The list, first row selected](1.png)\n"
        "![The mark goes down the rows](demo.webm)\n\n"
        "## Not checked\nNothing left out.\n\n## Needs from you\nNothing.\n\n"
        "## Details\n- A fake run: no code changed.\n"
    )


def _chat_report(folder: Path, title: str) -> None:
    """What `files.report_rules` ask for: two pictures, and only the parts that fit."""
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("1.png", "2.png"):
        shutil.copyfile(MEDIA / "1.png", folder / name)
    (folder / step_report.FILE).write_text(
        f"# {title}\n\nThe list shows which row is selected.\n\n"
        "## See it\n![The list, first row selected](1.png)\n![The same list, wider](2.png)\n\n"
        "## Not checked\n- The list with 1000 rows.\n"
    )


REPLY = ["This is ", "a fake ", "answer. ", "The folder ", "has one file."]
# `md …` gets this: each markdown construct, the fence split like a stream, markup left as text.
MARKDOWN = [
    "## Hello\n\nSome **bold**, `code` and [a link](https://example.org/x).\n\n",
    "- one\n  - nested\n- two\n\n",
    "```python\nprint(",
    "'hi')\n```\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n",
    "<b>hi</b><script>window.__xss = 1</script>",
]
TOOL = {
    "type": "tool",
    "id": "fake_tool",
    "name": "Bash",
    "line": "Bash ls",
    "input": "command: ls",
}
TOOL_RESULT = {"type": "tool_result", "id": "fake_tool", "error": False, "text": "README.md"}
# A message that starts with "graph" asks the demo project's graph instead (657).
GRAPH_COMMAND = (
    'graphify affected "list_items()" --relation calls --relation imports_from --depth 3 '
    "--graph graph.json"
)
GRAPH_TOOL = TOOL | {
    "line": "Asked the graph: affected list_items() --relation calls --relation imports_from"
    " --depth 3",
    "input": f"command: {GRAPH_COMMAND}",
}
GRAPH_RESULT = TOOL_RESULT | {
    "text": "- serve() [calls] src/api.py:L9\n- draw_list() [calls] src/ui.py:L6",
    "nodes": ["src_api_serve", "src_ui_draw_list"],  # as hubd adds them when it has a graph.json
}
# The answer to it names two nodes and one thing that is not in the graph (659: chips).
GRAPH_REPLY = [
    "Asked ",
    "the graph. ",
    "",
    "`list_items()` is called by `draw_list()` in `src/ui.py`. ",
    "`not_a_node()` is not in it.",
]


# FakeChat's answer to the explainer prompt (660): the demo project's page, with every block.
EXPLAINER = """type: ml

## In one sentence

A list app that learns from its items and runs the model on a small device.

```kpis
40 | code graph nodes
7 | stages
2 | models
```

## The problem

A list is easy to keep in your head until it grows. This app stores it, shows it and guesses
the next item from the ones before.

## Big picture

`serve()` in `src/api.py` hands the items of `list_items()` to `draw_list()` in `src/ui.py`.
The same items feed `read_csv()` in `src/data.py`, and the model built from them ends up on
the device.

## Stages

**Data.** `read_csv()` reads the items, `clean()` drops broken rows.
**Windows / prep.** `make_windows()` cuts them into windows of 8.
**Features.** `feature_table()` turns each window into numbers with `rms()` and `fft_bands()`.
**Split.** `chronological_split()` keeps the last items for the test.
**Models.** `train_tree()` and `train_cnn()`, compared by `evaluate()`.
**Shrink.** `quantize_int8()` makes the CNN fit.
**On the device.** `export_tflite()` and `flash()`.

```stages
data | the list file | clean rows | 3 items | src/data.py
windows / prep | clean rows | windows | 8 per window | src/windows.py
features | windows | a feature table | 2 features | src/features.py
split | the table | train and test | last 20 % | src/data.py
models | train set | 2 models | tree, CNN | src/train.py
shrink | the CNN | an int8 model | 4x smaller | src/shrink.py
on the device | int8 model | a guess | 1 board | src/device.py
```

## Key ideas

**One way in.** Every screen gets its items through `serve()`.
**Time order.** `chronological_split()` never tests on items older than the train set.

## Results

```bars
tree accuracy | 81
CNN accuracy | 86
```

## Weak spots

No test covers `draw_list()`.

## How to run

`python -m src.api`

## Glossary

**API**: the part that answers requests.
**int8**: numbers stored in one byte, so the model fits on the board.
"""


# FakeChat's answer to the client report prompt (811a): no step id, no hours, a Next line.
REPORT = """# Demo client: sprint 2

This sprint, the notes app learned to keep your notes in order.

- **Notes in order.** Your notes now show newest first, so today's note is always on top.
- **Search.** You can find a note by any word in it.

**Next:** sharing a note with a link.
"""


class FakeChat:
    """ChatRunner without Claude: each message gets REPLY in deltas, one tool call, `turn_end`.

    A message "run <command>" asks permission for Bash first, as Claude would. A message that
    starts with "stall" takes 40 times longer, one that starts with "graph" asks the graph. The
    explainer prompt asks the graph and gets EXPLAINER; the client report prompt gets REPORT.
    A "new-sprint-step" message writes a step's spec and command, a card for each (1114); ending
    in "(command first)", in the other order. "report <title>" writes the chat's report (1705).
    One that starts with "limit" finds the account full (1706).

    `sessions`: it writes each chat down there, in the lines of Claude's own session files.
    """

    def __init__(self, on_event: ChatEvent, delay: float = 0.05, sessions: Path | None = None):
        self.sessions = sessions
        self.on_event = on_event
        self.delay = delay
        self.turns: dict[str, asyncio.Task[None]] = {}  # the turn under way, per open chat
        self.chats: set[str] = set()
        self.models: dict[str, str] = {}
        self.cwds: dict[str, Path] = {}
        self.told: dict[str, str] = {}  # its `system`
        self.ask = no_one
        self.opened: list[tuple[str, str, str | None]] = []  # (chat id, model, effort) per open
        self.systems: list[str | None] = []  # `system` per open
        self.workspaces: list[int | None] = []  # `workspace` per open
        self.accounts: list[str] = []  # `account` per open

    async def open(
        self,
        chat_id: str,
        cwd: Path,
        model: str,
        effort: str | None,
        system: str | None = None,
        scratch: bool = False,
        workspace: int | None = None,
        account: str = "claude",
    ) -> None:
        self.opened.append((chat_id, model, effort))
        self.models[chat_id] = model
        self.cwds[chat_id] = cwd
        self.told[chat_id] = system or ""
        self.systems.append(system)
        self.workspaces.append(workspace)
        self.accounts.append(account)
        self.chats.add(chat_id)

    async def send(self, chat_id: str, text: str) -> None:
        if chat_id not in self.chats:
            await self.on_event(chat_id, {"type": "error", "message": "chat is not open"})
            return
        # Like claude, a message sent mid-turn waits for the turn before it.
        previous = self.turns.get(chat_id)
        self.turns[chat_id] = asyncio.create_task(self._turn(chat_id, text, previous))

    async def stop(self, chat_id: str, now: bool = False) -> None:
        self.chats.discard(chat_id)
        if task := self.turns.pop(chat_id, None):
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def close(self, chat_id: str) -> None:
        await self.stop(chat_id)

    async def _turn(self, chat_id: str, text: str, previous: asyncio.Task[None] | None) -> None:
        if previous:
            await asyncio.gather(previous, return_exceptions=True)
        self._note(chat_id, "user", {"type": "text", "text": text})
        reply = REPLY
        delay = self.delay * 40 if text.startswith("stall") else self.delay  # time to press Stop
        if text.startswith("md "):
            reply = MARKDOWN
        if text.startswith("limit"):
            reply = []
            said = "You've hit your session limit"
            await self.on_event(chat_id, {"type": "error", "message": said, "code": RATE_LIMIT})
        if text.startswith("graph"):
            reply = GRAPH_REPLY
        if text.startswith(HEAD):  # hubd's explainer prompt (660): the page, a paragraph a delta
            reply = [x + "\n\n" for x in EXPLAINER.split("\n\n")]
        if text.startswith(REPORT_HEAD):  # hubd's client report prompt (811a)
            reply = [x + "\n\n" for x in REPORT.split("\n\n")]
        if text.startswith("run "):
            answer = await self.ask(chat_id, "Bash", {"command": text.removeprefix("run ")})
            if answer["behavior"] != "allow":
                reply = [f"Not run: {answer['message']}"]
        if text.startswith("report ") and (where := report_folder_in(self.told[chat_id])):
            _chat_report(where, text.removeprefix("report "))
            reply = ["The report is written."]
        if "new-sprint-step" in text:
            reply = await self._new_step(chat_id, text, delay)
        for piece in reply[:3]:
            await self.on_event(chat_id, {"type": "text", "text": piece})
            await sleep(delay)
        if reply is REPLY or reply is GRAPH_REPLY or text.startswith(HEAD):
            graph = reply is not REPLY
            await self.on_event(chat_id, GRAPH_TOOL if graph else TOOL)
            await sleep(delay)
            await self.on_event(chat_id, GRAPH_RESULT if graph else TOOL_RESULT)
        self._note(chat_id, "assistant", {"type": "text", "text": "".join(reply)})
        for piece in reply[3:]:
            await self.on_event(chat_id, {"type": "text", "text": piece})
            await sleep(delay)
        end = {
            "type": "turn_end",
            "model": self.models.get(chat_id),
            "cost_usd": 0.02,
            "input_tokens": 4100,
            "output_tokens": 380,
        }
        await self.on_event(chat_id, end | {"duration_ms": int(delay * 1000 * len(reply))})

    def _note(self, chat_id: str, who: str, block: dict) -> None:
        if self.sessions:
            line = {"type": who, "timestamp": datetime.now(UTC).isoformat()}
            line["message"] = {"role": who, "content": [block]}
            path = self.sessions / "-fake" / f"{chat_id}.jsonl"
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a") as f:
                f.write(json.dumps(line, separators=(",", ":")) + "\n")

    async def _new_step(self, chat_id: str, text: str, delay: float) -> list[str]:
        """What the `new-sprint-step` skill writes, the next free id of the sprint; the reply."""
        cwd = self.cwds[chat_id]
        sprint = m[1] if (m := re.search(r"of sprint (\d+)", text)) else "1"
        used = [*cwd.glob("sprint/*.md"), *cwd.glob(".claude/commands/sprint-*.md")]
        # A step made in the vault alone has no spec: the demo's `<name>-repo` sits next to it.
        used += cwd.parent.glob(f"projects/{cwd.name.removesuffix('-repo')}/steps/*.md")
        ids = [int(m[1]) for p in used if (m := re.match(rf"(?:sprint-)?({sprint}\d\d)\D", p.name))]
        step_id = str(max(ids, default=int(sprint) * 100) + 1)
        said = text.partition("The step should:")[2].strip()
        title = said.removesuffix("(command first)").strip().partition("\n")[0][:60] or "A new step"
        spec = f"# Step {step_id} — {title}\n\n## Goal\n{title}\n"
        files = [
            (cwd / "sprint" / f"{step_id}-new-step.md", spec),
            (
                cwd / ".claude" / "commands" / f"sprint-{step_id}.md",
                f"---\ndescription: Sprint {step_id} - {title}\nmodel: haiku\nhours: 1\n"
                f"---\n{spec}",
            ),
        ]
        if said.endswith("(command first)"):
            files.reverse()
        for n, (path, content) in enumerate(files):
            given = {"file_path": str(path), "content": content}
            call = {"type": "tool", "id": f"fake_write_{step_id}_{n}", "name": "Write"}
            line = tool_line("Write", given, cwd)
            shown = f"file_path: {path}\ncontent: {content}"
            await self.on_event(chat_id, call | {"line": line, "input": shown})
            answer = await self.ask(chat_id, "Write", given)
            allowed = answer["behavior"] == "allow"
            if allowed:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content)
            result = {"type": "tool_result", "id": call["id"], "error": not allowed, "text": ""}
            await self.on_event(chat_id, result)
            if not allowed:
                return [f"Not written: {answer['message']}"]
            await sleep(delay * 20)  # hubd sees the first file before the second lands
        return [f"Wrote step {step_id}: ", title]


def _spec_tasks(cwd: Path, step_id: str) -> list[str]:
    """`- ` lines under `## Tasks` in `sprint/<id>-*.md`."""
    spec = next(iter(sorted(cwd.glob(f"sprint/{step_id}-*.md"))), None)
    if spec is None:
        raise FileNotFoundError(f"no spec sprint/{step_id}-*.md in {cwd}")
    lines = split_sections(spec.read_text()).get("Tasks", [])
    return [line.removeprefix("- ") for line in lines if line.startswith("- ")]
