#!/usr/bin/env python
"""Laptop and phone together (1222): a demo hubd, the emulator, and a stand-in for Syncthing that
copies `phone/` and the reports both ways. It taps through the app and checks what hubd did.

    # once, with the release build
    android/emulator.sh start && android/emulator.sh app && android/emulator.sh finger
    uv run python scripts/phone-walk.py [walk] [steer] [bad] [bulk] [folder] [new] [report]
        [--shots DIR]

`walk`: a step runs, a question answered, a message, the report, changes, the rerun with the app
closed and its notification, checked, tomorrow planned, approve the sprint.
`steer`: a wrong finger and the right one, a step started, its permission allowed, stopped and gone
on; a new chat, a command allowed and one denied, a message with a picture, stop.
`bad`: laptop off, files in the wrong order, a file twice, a forged one.
`bulk`: a bulk run, a pick between designs in its last report, undo, check all.
`folder`: a new chat in a folder of the last ones, in a typed one, and in a refused one (1611d);
pictures at font size 1 and 1.3.
`new`: what 0.11.0 added (1612): the usage page and its live numbers, files Claude made, the test
panel, and the laptop's screen turned off from the line on top.
`report`: a chat writes a report with two pictures and a new version of it, and a running step has
one before it is done (1705); pictures at font size 1 and 1.3.
Throwaway vault and key, port 8766; never `~/Hub`.
"""

import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from hubd import phone_inbox
from hubd.demo import demo_vault, git

PORT = 8766
URL = f"http://127.0.0.1:{PORT}"
KEY = "DEM0DEM0DEM0DEM0DEM0"
APP = "dev.anis.sprinthub"
ON_PHONE = "/sdcard/Hub"
TITLES = {"101": "Read the dates", "102": "Show the dates"}
ASKS = "Should the oldest come first?"
NEW = "I also accept 22.12.2026 now."


# The laptop


def make(work: Path) -> Path:
    """The demo vault with one project more, `walk`: sprint 1, two steps, `review: sprint`."""
    vault = demo_vault()
    repo, project = vault / "walk-repo", vault / "projects" / "walk"
    for folder in (repo / "sprint", repo / ".claude" / "commands", project / "steps"):
        folder.mkdir(parents=True)
    (project / "project.md").write_text(
        "---\nname: walk\nrepo: walk-repo\nmodel: haiku\nmerge: manual\nreview: sprint\n---\n"
    )
    (repo / "sprint" / "README.md").write_text(
        "# Walk\n\n## Sprints\n\n| Sprint | Track | Version | Goal | Planned | Actual | Status |\n"
        "|---|---|---|---|---|---|---|\n| 1 | personal | 0.1.0 | Dates | 3 h | | current |\n"
    )
    (repo / ".gitignore").write_text("sprint/\n")
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "hubd demo")
    git(repo, "config", "user.email", "demo@hubd.invalid")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "base")
    for step, title in TITLES.items():
        tasks = "".join(f"- {t}\n" for t in ("Write the test", "Write the code", "Try it"))
        (repo / "sprint" / f"{step}-dates.md").write_text(f"# {title}\n\n## Tasks\n{tasks}")
        (project / "steps" / f"{step}.md").write_text(
            f"---\nstep: {step}\ntitle: {title}\nstate: todo\nby: claude\nsprint: 1\n"
            f"branch: step/{step}-dates\n---\n\n## Runs\n\n## Review\nverdict:\ncomment:\n"
        )
    (work / "claude" / "-repo").mkdir(parents=True)
    (work / "phone.key").write_text(f"{KEY}\n")
    for name in ("Work/website", "Projects/garden", ".ssh"):
        (work / "home" / name).mkdir(parents=True)
    return vault


def serve(vault: Path, work: Path) -> None:
    """The demo's hubd as `hubd serve` runs it: the key, session files, and state on disk."""
    import uvicorn

    from hubd.api import create_app
    from hubd.daemon import Hub
    from hubd.demo import RecordingNotifier, demo_settings, demo_usage
    from hubd.internship import FakeInternship
    from hubd.resources import FakePc
    from hubd.runners.fake import FakeChat, FakeRunner
    from hubd.settings import Current

    def say(session: str, text: str) -> None:
        at = datetime.now().astimezone().isoformat()
        line = {"type": "assistant", "timestamp": at}
        line["message"] = {"content": [{"type": "text", "text": text}]}
        with (work / "claude" / "-repo" / f"{session}.jsonl").open("a") as f:
            f.write(json.dumps(line, separators=(",", ":")) + "\n")

    class Runner(FakeRunner):
        """Commits like Claude, and runs the real hook after each round of tools."""

        def running(self, session_id: str) -> bool:
            task = self.tasks.get(session_id)
            return bool(task and not task.done())

        async def _run(self, session_id, step, cwd) -> None:
            # `slow`: a run long enough to tap through the app meanwhile.
            self.delay = 8 if (work / "slow").exists() else 1
            if step.branch:
                git(cwd, "switch", "-q", step.branch)
                with (cwd / f"dates-{step.step}.txt").open("a") as f:
                    f.write(f"run {len(step.runs)}\n")
                git(cwd, "add", ".")
                git(cwd, "commit", "-q", "-m", f"step {step.step}, run {len(step.runs)}")
            if self.resumed and self.resumed[-1][0] == session_id:
                await asyncio.sleep(2)  # as in `_hooks`
                say(session_id, f"Done: {NEW}")
            else:
                say(session_id, "I start with the test.")
            hooks = asyncio.create_task(self._hooks(session_id, step.step))
            try:
                await super()._run(session_id, step, cwd)
            finally:
                hooks.cancel()

        async def _hooks(self, session_id: str, step_id: str) -> None:
            event = {"hook_event_name": "PostToolBatch", "session_id": session_id}
            while True:
                hook = await asyncio.create_subprocess_exec(
                    *(sys.executable, "-m", "hubd.hook"),
                    env=os.environ | {"HUB_RUN": step_id, "HUB_URL": URL},
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                )
                out, _ = await hook.communicate(json.dumps(event).encode())
                if out:
                    await asyncio.sleep(2)  # Claude thinks: the chat is in order by the second
                    say(session_id, f"Got your message. {NEW}")
                await asyncio.sleep(1)

    hub = Hub(
        vault,
        lambda ended: Runner(ended),
        RecordingNotifier(),
        internship=FakeInternship(vault / "internship"),
        state=work / "state" / "bulk.json",
        limits_of=demo_usage(),
        home=work / "home",  # of its own: a chat in a folder never sees Anis's
    )
    app = create_app(
        hub,
        demo=True,
        current=Current(demo_settings(vault)),
        chat=lambda on: FakeChat(on, delay=0.5, sessions=work / "claude"),
        phone_key=work / "phone.key",
        sessions=work / "claude",
        pc=FakePc(lambda: [e.step.runs[-1].session for e in hub._on() if e.step.runs]),
    )
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")


class Laptop:
    def __init__(self, work: Path):
        self.work, self.vault = work, make(work)
        self.process: subprocess.Popen | None = None

    def on(self) -> None:
        args = [sys.executable, __file__, "serve", str(self.vault), str(self.work)]
        self.process = subprocess.Popen(args)
        until("hubd answers", lambda: self.get("/health"))

    def off(self) -> None:
        if self.process:
            self.process.terminate()
            self.process.wait(20)
            self.process = None

    def get(self, path: str):
        try:
            with urllib.request.urlopen(URL + path, timeout=5) as answer:
                return json.loads(answer.read())
        except OSError:
            return None

    def post(self, path: str, body: dict | None = None) -> None:
        data = None if body is None else json.dumps(body).encode()
        headers = {"Content-Type": "application/json"}
        request = urllib.request.Request(URL + path, data, headers, method="POST")
        urllib.request.urlopen(request, timeout=60)

    def step(self, project: str, step: str) -> dict:
        return next(s for s in self.get(f"/projects/{project}/steps") if s["step"] == step)

    def state(self) -> dict:
        return json.loads((self.vault / "phone" / "state.json").read_text())

    def run(self, step: str) -> None:
        """Run a step of `walk` to its end."""
        self.post(f"/steps/walk/{step}/start")
        until(f"{step} is done", lambda: self.step("walk", step)["state"] == "done", 60)

    def log(self, *args: str) -> str:
        repo = self.vault / "walk-repo"
        return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True).stdout


# The phone


def adb(*args: str, binary: bool = False):
    sdk = os.environ.get("ANDROID_HOME") or next(
        line.partition("=")[2]
        for line in (Path(__file__).parents[1] / "android/local.properties").read_text().split("\n")
        if line.startswith("sdk.dir=")
    )
    done = subprocess.run(
        [f"{sdk}/platform-tools/adb", "-s", "emulator-5580", *args], capture_output=True
    )
    return done.stdout if binary else done.stdout.decode(errors="replace")


class Phone:
    def __init__(self, shots: Path | None):
        self.shots = shots
        self.last: list[tuple[str, str, tuple[int, int]]] = []  # `nodes`, until something is tapped
        if "device" not in adb("get-state"):
            sys.exit("no emulator: android/emulator.sh start, app, finger")

    def fresh(self) -> None:
        """The app as just installed, with access to the files, no vault."""
        adb("shell", "pm", "clear", APP)
        adb("shell", "rm", "-rf", ON_PHONE)
        adb("shell", "mkdir", "-p", ON_PHONE)
        adb("shell", "appops", "set", "--uid", APP, "MANAGE_EXTERNAL_STORAGE", "allow")
        adb("shell", "pm", "grant", APP, "android.permission.POST_NOTIFICATIONS")
        self.open()

    def open(self) -> None:
        adb("shell", "am", "start", "-W", "-n", f"{APP}/.MainActivity")
        self.unlock()

    def unlock(self) -> None:
        """Finger 1 when the app asks for it."""

        def is_open() -> bool:
            here = self.nodes()
            if self.find("Confirm that it is you", here):
                self.touch(1)
            elif here and not self.find("Locked", here):
                return True
            return False

        until("the app is open", is_open)

    def touch(self, finger: int) -> None:
        adb("emu", "finger", "touch", str(finger))
        time.sleep(0.3)
        adb("emu", "finger", "remove")
        self.last = []

    def nodes(self) -> list[tuple[str, str, tuple[int, int]]]:
        """(text, description, centre) of all that is on the screen, from the top."""
        # Removed first: a dump that fails must not give the screen of before.
        adb("shell", "rm", "-f", "/sdcard/ui.xml")
        adb("shell", "uiautomator", "dump", "/sdcard/ui.xml")
        out = []
        for node in re.findall(r"<node[^>]*>", adb("shell", "cat", "/sdcard/ui.xml")):
            text, label, at = (
                re.search(rf' {k}="([^"]*)"', node)[1] for k in ("text", "content-desc", "bounds")
            )
            x1, y1, x2, y2 = map(int, re.findall(r"\d+", at))
            out.append((text, label, ((x1 + x2) // 2, (y1 + y2) // 2)))
        self.last = out
        return out

    def find(self, text: str, nodes: list | None = None) -> tuple[int, int] | None:
        nodes = nodes or self.nodes()
        same = (at for t, d, at in nodes if text in (t, d))
        return next(same, next((at for t, d, at in nodes if text in t or text in d), None))

    def see(self, text: str, seconds: float = 40) -> tuple[int, int]:
        return until(f"the phone shows “{text}”", lambda: self.find(text), seconds)

    def tap(self, text: str, seconds: float = 40) -> None:
        # A look costs 2 s: the last one will do when nothing was touched since.
        x, y = (self.last and self.find(text, self.last)) or self.see(text, seconds)
        adb("shell", "input", "tap", str(x), str(y))
        self.last = []
        time.sleep(0.6)

    def scroll_to(self, text: str) -> None:
        for _ in range(12):
            if self.find(text):
                return
            adb("shell", "input", "swipe", "500", "1700", "500", "900", "250")
            self.last = []
        sys.exit(f"FAILED: “{text}” is not on this page")

    def write(self, label: str, text: str) -> None:
        self.tap(label)
        adb("shell", "input", "text", text.replace(" ", "%s"))
        self.last = []

    def back(self) -> None:
        adb("shell", "input", "keyevent", "BACK")
        self.last = []
        time.sleep(0.6)

    def shot(self, name: str) -> None:
        if self.shots:
            self.shots.mkdir(parents=True, exist_ok=True)
            (self.shots / f"{name}.png").write_bytes(
                adb("exec-out", "screencap", "-p", binary=True)
            )

    def photo(self) -> None:
        """One picture in the gallery."""
        picture = Path(__file__).parents[1] / "tests/fixtures/phone/reports/demo/103/1.png"
        to = "/sdcard/Pictures/phone-walk.png"
        adb("push", str(picture), to)
        scan = ("--uri", "content://media", "--method", "scan_file", "--arg", to)
        adb("shell", "content", "call", *scan)

    def told(self) -> list[str]:
        """The titles of the notifications of the app."""
        shade = adb("shell", "dumpsys", "notification", "--noredact")
        mine = [r for r in shade.split("NotificationRecord(")[1:] if f"pkg={APP} " in r]
        return [t for r in mine for t in re.findall(r"android\.title=String \((.*)\)", r)]

    def inbox(self) -> list[str]:
        names = adb("shell", "ls", f"{ON_PHONE}/phone/inbox").split()
        return sorted(n for n in names if re.fullmatch(rf"{phone_inbox.ID}\.json", n))


class Sync(threading.Thread):
    """Syncthing's part: copies what changed, beside it and renamed; removes what was removed."""

    def __init__(self, vault: Path):
        super().__init__(daemon=True)
        self.vault, self.on = vault, True
        self.sent: dict[Path, int] = {}  # what the phone has of the laptop's files
        self.taps: set[str] = set()  # inbox files both sides had
        self.pictures: set[str] = set()  # and pictures

    def run(self) -> None:
        while True:
            if self.on:
                self.once()
            time.sleep(0.5)

    def once(self) -> None:
        self.taken("inbox", (".json",), self.taps)
        self.taken("pictures", (".jpg", ".png"), self.pictures)
        files = [
            *self.vault.glob("phone/chats/*/*.json"),
            *self.vault.glob("phone/free-chats/*.json"),
            *(p for p in self.vault.glob("projects/*/reports/*/*") if p.is_file()),
            *self.vault.glob("phone/files/*"),
            *self.vault.glob("phone/chat-reports/*/*"),
            *(self.vault / "phone" / f"{n}.json" for n in ("files", "resources", "state")),
        ]
        for path in files:
            if path.is_file() and self.sent.get(path) != (at := path.stat().st_mtime_ns):
                self.push(path)
                self.sent[path] = at
        for path in [p for p in self.sent if not p.exists()]:
            adb("shell", "rm", "-f", f"{ON_PHONE}/{path.relative_to(self.vault)}")
            del self.sent[path]

    def taken(self, folder: str, ends: tuple[str, ...], had: set[str]) -> None:
        """What the phone writes: to the laptop, and gone from the phone once hubd took it."""
        there = set(adb("shell", "ls", f"{ON_PHONE}/phone/{folder}").split())
        for name in sorted(n for n in there if n.endswith(ends)):
            if name not in had:
                self.pull(name, folder)
                had.add(name)
            elif not (self.vault / "phone" / folder / name).exists():
                adb("shell", "rm", f"{ON_PHONE}/phone/{folder}/{name}")
                had.discard(name)

    def pull(self, name: str, folder: str = "inbox") -> None:
        to = self.vault / "phone" / folder / name
        to.parent.mkdir(parents=True, exist_ok=True)
        adb("pull", f"{ON_PHONE}/phone/{folder}/{name}", f"{to}.tmp")
        Path(f"{to}.tmp").rename(to)
        if folder == "inbox":
            self.taps.add(name)

    def push(self, path: Path, name: str | None = None) -> None:
        to = f"{ON_PHONE}/{name or path.relative_to(self.vault)}"
        adb("shell", "mkdir", "-p", str(Path(to).parent))
        adb("push", str(path), f"{to}.tmp")
        adb("shell", "mv", f"{to}.tmp", to)


# What is checked


START = time.monotonic()


def until(what: str, true, seconds: float = 30):
    """The first true answer; the walk ends when there is none in time."""
    end = time.monotonic() + seconds
    while True:
        if found := true():
            print(f"{time.monotonic() - START:6.1f} s  {what}", flush=True)
            return found
        if time.monotonic() > end:
            raise SystemExit(f"FAILED after {seconds:.0f} s: {what}")
        time.sleep(0.3)


def pair(phone: Phone) -> None:
    phone.tap("Pair this phone")
    phone.write("Code from the laptop", KEY.lower())
    phone.tap("Pair")
    until("the phone is paired", lambda: not phone.find("Pair this phone"))


def project(phone: Phone) -> None:
    """Open `walk`: its tab, or the list behind the + when it has none yet."""
    while not phone.find("All projects"):  # a chat or a report is open
        phone.back()
    if at := phone.find("walk", phone.last):  # its tab: the bar is above all else
        adb("shell", "input", "tap", *map(str, at))
        phone.last = []
        return
    phone.tap("All projects")
    # “needs you” names it too, and comes first: the row of the project is the last one.
    for _ in range(3):
        adb("shell", "input", "swipe", "500", "1700", "500", "600", "250")
    rows = [at for text, label, at in phone.nodes() if "walk" in (text, label)]
    adb("shell", "input", "tap", *map(str, rows[-1]))
    phone.last = []
    time.sleep(0.6)


def read(phone: Phone, step: str) -> None:
    """Open the report of a finished step from its project."""
    project(phone)
    phone.scroll_to(TITLES[step])
    phone.tap(TITLES[step])
    phone.see("What changed")


def walk(laptop: Laptop, phone: Phone, sync: Sync) -> None:
    def laptop_step(step: str = "101") -> dict:
        return laptop.step("walk", step)

    (laptop.work / "slow").touch()
    laptop.post("/steps/walk/101/start")
    questions = laptop.vault / "walk-repo" / "sprint" / "questions"
    questions.mkdir()
    (questions / "101.md").write_text(f"# Step 101\n- [ ] {ASKS} (recommended: yes)\n")
    project(phone)
    phone.see("101 asks you")
    phone.shot("0-question")
    phone.tap("Yes")
    until("the answer is in the file", lambda: "→ Yes" in (questions / "101.md").read_text())
    (laptop.work / "slow").unlink()  # the run has read it by now; the next ones are quick
    phone.scroll_to(TITLES["101"])
    phone.shot("1-project")
    phone.tap(TITLES["101"])  # it runs: its chat opens
    phone.see("I start with the test.")
    phone.write("Message to 101", "Also accept 22.12.2026")
    phone.tap("Send")
    phone.see("Claude got it")
    phone.see("Got your message.")
    assert laptop_step()["state"] == "doing", "it went in while Claude worked"
    phone.shot("2-chat")
    phone.back()  # the keyboard, then the chat
    phone.back()
    until("101 is done", lambda: laptop_step()["state"] == "done", 60)

    project(phone)
    phone.tap("All projects")
    phone.tap("Settings")
    phone.scroll_to("Notify me")
    phone.tap("Notify me")
    phone.scroll_to("A step is done")
    phone.tap("A step is done")  # off by itself
    phone.back()
    read(phone, "101")
    phone.shot("3-report")
    phone.tap("Ask changes")
    phone.write("What to change", "Sort them by day")
    # The ack must come while the app is closed: only its service sees it.
    sync.on = False
    time.sleep(1)
    phone.tap("Send changes")
    until("the changes are on their way", phone.inbox)
    adb("shell", "input", "keyevent", "HOME")
    phone.last = []
    time.sleep(1)
    assert "walk 101" not in phone.told(), "what waited when it was turned on is no news"
    sync.on = True
    until("hubd has the changes", lambda: laptop_step()["state"] == "changes")
    laptop.post("/steps/walk/101/start")
    until("the rerun is done", lambda: laptop_step()["state"] == "done", 60)
    assert "step 101, run 2" in laptop.log("log", "--oneline", "sprint/1")
    until("it is told with the app closed", lambda: "walk 101" in phone.told())
    adb("shell", "cmd", "statusbar", "expand-notifications")
    time.sleep(1)
    phone.shot("3b-notification")
    phone.tap("walk 101")
    phone.unlock()
    phone.see("What changed")
    phone.tap("Checked")
    until("101 is checked", lambda: laptop_step()["checked"])

    laptop.run("102")
    read(phone, "102")
    phone.tap("Checked")
    until("102 is checked", lambda: laptop_step("102")["checked"])

    tomorrow = (date.today() + timedelta(days=1)).isoformat()

    def lane() -> dict | None:
        lanes = next(d["lanes"] for d in laptop.state()["plan"] if d["date"] == tomorrow)
        return next((x for x in lanes if x["project"] == "notes"), None)

    project(phone)
    phone.tap("All projects")
    phone.tap("Plan")  # the button under the list
    phone.tap("Tomorrow")  # the day of the plan
    had = lane()
    phone.scroll_to("Take notes out" if had else "Add notes")
    phone.tap("Take notes out" if had else "Add notes")
    until("tomorrow is planned", lambda: bool(lane()) != bool(had))
    phone.shot("3c-tomorrow")

    project(phone)
    phone.scroll_to("Approve sprint 1")
    phone.shot("4-ready")
    phone.tap("Approve sprint 1")
    phone.shot("5-approve")
    phone.tap("Approve")
    until("the sprint is approved", lambda: laptop_step("102")["state"] == "approved")
    adb("shell", "input", "swipe", "500", "700", "500", "1900", "150")  # what was sent is on top
    phone.see("Done on the laptop")
    phone.shot("6-done")
    files = laptop.log("ls-tree", "--name-only", "main").split()
    assert {"dates-101.txt", "dates-102.txt"} <= set(files), files
    print("walk: all of it worked")


def steer(laptop: Laptop, phone: Phone) -> None:
    def run() -> str | None:
        steps = laptop.state()["steps"]
        return next(s["run"] for s in steps if (s["project"], s["step"]) == ("walk", "101"))

    def chat() -> dict:
        return next((c for c in laptop.state()["chats"] if c["project"] == "walk"), {})

    def said(text: str) -> bool:
        path = laptop.vault / (chat().get("file") or "none")
        return path.is_file() and text in path.read_text()

    print("-- the finger")
    adb("shell", "am", "force-stop", APP)
    adb("shell", "am", "start", "-W", "-n", f"{APP}/.MainActivity")
    phone.see("Confirm that it is you")
    phone.touch(2)
    time.sleep(1)
    assert phone.find("Confirm that it is you"), "a wrong finger must not open it"
    phone.back()  # the sheet
    phone.see("Use your finger")
    words = " ".join(f"{text} {label}" for text, label, _ in phone.nodes())
    assert "walk" not in words and "demo" not in words, f"nothing may show: {words}"
    phone.shot("s1-locked")
    phone.tap("Use your finger")
    phone.unlock()

    print("-- a step")
    (laptop.work / "slow").touch()
    project(phone)
    phone.scroll_to(TITLES["101"])
    phone.tap(TITLES["101"])
    phone.shot("s2-before")
    phone.tap("start 101")
    until("101 runs", lambda: run() == "running")
    asks = permission(laptop, "rm -r build && make")
    project(phone)
    phone.tap(TITLES["101"])
    phone.see("rm -r build")
    phone.shot("s3-permission")
    time.sleep(1)
    phone.tap("allow once")
    answer = json.loads(asks.communicate(timeout=60)[0])
    assert answer["hookSpecificOutput"]["decision"] == {"behavior": "allow"}, answer
    phone.tap("Stop Claude")
    phone.tap("stop")
    until("101 is stopped", lambda: run() == "gone")
    assert laptop.step("walk", "101")["state"] == "doing"
    (laptop.work / "slow").unlink()
    phone.see("go on 101")
    phone.shot("s4-stopped")
    phone.tap("go on 101")
    until("101 is done", lambda: laptop.step("walk", "101")["state"] == "done", 60)

    print("-- a chat")
    project(phone)
    phone.write("new chat in walk", "run make test")
    phone.tap("Send")
    until("the chat asks", lambda: chat().get("run") == "asks")
    phone.see("make test")
    phone.see("allow once")
    phone.shot("s5-chat")
    time.sleep(1)
    phone.tap("allow once")
    until("Claude is done", lambda: "run" in chat() and chat()["run"] is None)
    assert not said("Not run"), "it was allowed"
    phone.write("Message", "run rm notes.txt")
    phone.tap("Send")
    until("the chat asks again", lambda: chat()["run"] == "asks")
    phone.see("allow once")  # its message has "no" in it too, and is there first
    time.sleep(1)
    phone.tap("no")
    until("Claude heard the no", lambda: said("Not run: Anis denied this call"))

    phone.photo()
    phone.tap("Add a picture")
    phone.tap("gallery")
    phone.tap("Photo taken on")
    phone.tap("Add")
    phone.see("Take picture 1 out")
    phone.write("Message", "What is this")
    phone.shot("s6-picture")
    phone.tap("Send")
    kept = laptop.work / "state" / "pictures"
    until("the laptop has the picture", lambda: len(list(kept.glob("*/*"))) == 1)
    until("it is in the chat", lambda: said('"pictures":1'))
    until("the answered question is over", lambda: not phone.find("you said no"))
    until(
        "no copy is left between them",
        lambda: not adb("shell", "ls", f"{ON_PHONE}/phone/pictures").split(),
    )
    phone.write("Message", "stall for a while")
    phone.tap("Send")
    until("Claude works", lambda: chat()["run"] == "running")
    phone.tap("Stop Claude")
    phone.tap("stop")
    until("the chat is stopped", lambda: chat()["run"] is None)
    phone.shot("s7-after")
    assert {a["result"] for a in laptop.state()["acks"].values()} == {"done"}
    print("steer: all of it worked")


def permission(laptop: Laptop, command: str) -> subprocess.Popen:
    """The real hook beside a permission prompt of 101: a subagent's, `_hooks` speaks for Claude."""
    event = {"hook_event_name": "PermissionRequest", "tool_name": "Bash", "agent_id": "walk"}
    event |= {"tool_input": {"command": command}, "cwd": str(laptop.vault / "walk-repo")}
    event["session_id"] = laptop.step("walk", "101")["runs"][-1]["session"]
    hook = subprocess.Popen(
        [sys.executable, "-m", "hubd.hook"],
        env=os.environ | {"HUB_RUN": "101", "HUB_URL": URL},
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )
    hook.stdin.write(json.dumps(event).encode())
    hook.stdin.close()
    hook.stdin = None  # `communicate` would close it again
    return hook


def bad(laptop: Laptop, phone: Phone, sync: Sync) -> None:
    laptop.run("101")
    laptop.run("102")
    tomorrow = (date.today() + timedelta(days=1)).isoformat()

    def lane() -> tuple[str, str]:
        plan = laptop.state()["plan"]
        lanes = next(d["lanes"] for d in plan if d["date"] == tomorrow)
        return next((x["mode"], x["goal"]) for x in lanes if x["project"] == "demo")

    def acks() -> dict:
        return laptop.state()["acks"]

    print("-- the laptop is off for a while")
    read(phone, "101")
    sync.on = False
    laptop.off()
    phone.tap("Checked")
    phone.see("sent")  # back on the project; the row says so once the Undo time is over
    project(phone)
    phone.scroll_to(TITLES["102"])
    phone.tap(TITLES["102"])
    phone.tap("Open chat")
    phone.write("Message to 102", "Also sort them")
    phone.tap("Send")
    phone.see("Waiting for the laptop")
    phone.shot("7-laptop-off")
    adb("shell", "am", "force-stop", APP)
    time.sleep(5)
    phone.open()
    sent = phone.inbox()
    assert len(sent) == 2, sent
    laptop.on()
    sync.on = True
    until("both taps are acked", lambda: len(acks()) == 2, 60)
    until("the message is in", lambda: {a["result"] for a in acks().values()} == {"done"}, 60)
    assert laptop.step("walk", "101")["checked"]
    until("102 answered it", lambda: laptop.step("walk", "102")["state"] == "done", 60)
    until("the inbox is empty", lambda: not phone.inbox())

    print("-- files in the wrong order")
    phone.tap("All projects")
    phone.tap("Plan")  # the button under the list
    phone.tap("Tomorrow")  # the day of the plan
    phone.scroll_to("Take demo out")
    before = lane()
    sync.on = False
    time.sleep(1)
    phone.tap("with me")  # demo's, the first lane: the tap makes it "alone"
    state = laptop.state()
    goals = next(d["goals"]["demo"] for d in state["plan"] if d["date"] == tomorrow)
    goal = next(g for g in goals[:3] if g != before[1])
    steps = state["steps"]
    phone.tap(next(s["title"] for s in steps if (s["project"], s["step"]) == ("demo", goal)))
    older, newer = until("two taps", lambda: len(n := phone.inbox()) == 2 and n)
    sync.pull(newer)
    until("the newer is done", lambda: newer[:-5] in acks())
    sync.pull(older)
    until("the older is done", lambda: older[:-5] in acks())
    sync.on = True
    assert lane() == ("alone", goal) != before, f"the newer one must win: {lane()}"

    print("-- a file that comes twice")
    until("the inbox is empty", lambda: not phone.inbox())
    ack = acks()[sent[0][:-5]]
    again = signed(laptop.work, sent[0][:-5], "checked", project="walk", step="101", done_at=None)
    sync.push(again, f"phone/inbox/{sent[0]}")
    until("it is gone again", lambda: not phone.inbox() and sent[0] not in sync.taps)
    assert acks()[sent[0][:-5]] == ack

    print("-- a forged file")
    merged = laptop.log("rev-parse", "main")
    tap_id = f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-0badf11e"
    steps = {s["step"]: s["done_at"] for s in laptop.state()["steps"] if s["project"] == "walk"}
    forged = signed(
        laptop.work, tap_id, "approve_sprint", "X" * 20, project="walk", sprint=1, steps=steps
    )
    sync.push(forged, f"phone/inbox/{tap_id}.json")
    until("hubd removed it", lambda: tap_id + ".json" not in phone.inbox() and not phone.inbox())
    assert tap_id not in acks()
    assert laptop.log("rev-parse", "main") == merged
    assert laptop.step("walk", "101")["state"] == "done"
    project(phone)
    phone.shot("8-after")
    print("bad: all of it worked")


def bulk(laptop: Laptop, phone: Phone) -> None:
    def step(number: str) -> dict:
        return laptop.step("walk", number)

    def done_at() -> str:
        steps = laptop.state()["steps"]
        return next(s["done_at"] for s in steps if (s["project"], s["step"]) == ("walk", "102"))

    laptop.post("/projects/walk/bulk", {"count": 2, "sprint": 1})
    until("the run is done", lambda: step("102")["state"] == "done", 90)
    folder = laptop.vault / "projects" / "walk" / "reports" / "102"
    fixtures = Path(__file__).parents[1] / "tests/fixtures/phone/reports/demo/103"
    plain = (folder / "report.md").read_text()

    def designs(*names: str) -> None:
        part = "## Pick one\n"
        for number, name in enumerate(names):
            shutil.copyfile(fixtures / f"{number % 2 + 1}.png", folder / f"o{number}.png")
            part += f"### {name}\n![](o{number}.png)\nWhat is different in {name[0]}.\n"
        text = plain.replace("## Not checked", part + "\n## Not checked")
        (folder / "report.md").write_text(text)

    designs("A: one column", "B: two columns", "C: cards", "D: table")
    project(phone)
    phone.shot("b1-project")
    phone.tap("Read the last one")
    phone.see("more from this bulk run")
    phone.shot("b2-report")
    phone.scroll_to("Send pick")
    phone.shot("b3-four")
    designs("A: one column", "B: two columns")
    until("two designs", lambda: not phone.find("C: cards"))
    phone.scroll_to("Send pick")
    phone.tap("B: two columns")
    phone.shot("b4-two")
    before = done_at()
    phone.tap("Send pick")
    phone.see("You picked B")
    phone.shot("b5-picked")

    def chat() -> bool:
        files = laptop.vault.glob("phone/chats/walk/*.json")
        return any('I pick \\"B: two columns' in f.read_text() for f in files)

    until("the pick is in the chat", chat, 60)
    until("102 runs again", lambda: step("102")["state"] == "doing" or done_at() != before, 60)
    assert not phone.find("Which one?"), "the pick must stand while the step runs again"
    until("102 ran again", lambda: done_at() != before, 60)
    until("102 is done", lambda: step("102")["state"] == "done", 60)

    read(phone, "102")
    # The page comes back where it was left.
    for _ in range(6):
        adb("shell", "input", "swipe", "500", "800", "500", "1900", "150")
    phone.last = []
    time.sleep(1)
    phone.tap("more from this bulk run")
    phone.see("Read the dates")
    phone.shot("b6-folded")
    phone.tap("Check all 2")
    phone.see("Checked 2 steps", 10)
    phone.shot("b7-undo")
    phone.tap("Undo")
    time.sleep(12)
    assert not step("101")["checked"] and not step("102")["checked"], "undo must send nothing"
    assert not phone.inbox()
    read(phone, "102")
    phone.tap("Check all 2")
    until("both are checked", lambda: step("101")["checked"] and step("102")["checked"], 60)
    phone.shot("b8-after")
    print("bulk: all of it worked")


def signed(work: Path, tap_id: str, action: str, key: str = KEY, **fields: object) -> Path:
    at = datetime.now().astimezone().isoformat(timespec="seconds")
    payload = json.dumps({"version": 1, "id": tap_id, "made_at": at, "action": action} | fields)
    path = work / f"{tap_id}.json"
    path.write_text(json.dumps({"payload": payload, "sig": phone_inbox.sign(key, payload)}))
    return path


def folder(laptop: Laptop, phone: Phone) -> None:
    def chats(where: str) -> list[dict]:
        return [c for c in laptop.state()["chats"] if c.get("folder") == where]

    def new_chat() -> None:
        while not phone.find("All projects"):
            phone.back()
        phone.tap("All projects")
        phone.tap("New chat")
        phone.see("other folder")

    def shot(name: str) -> None:
        """At both font sizes; the app and its page stay."""
        time.sleep(1)
        phone.shot(name)
        adb("shell", "settings", "put", "system", "font_scale", "1.3")
        time.sleep(3)
        phone.unlock()
        phone.shot(f"{name}-large")
        adb("shell", "settings", "put", "system", "font_scale", "1.0")
        time.sleep(3)
        phone.unlock()

    # One chat ran there before: the phone gets its folder as one of the last.
    body = {"folder": "~/Work/website", "model": "sonnet", "effort": "low"}
    request = urllib.request.Request(
        URL + "/chats", json.dumps(body).encode(), {"Content-Type": "application/json"}
    )
    chat = json.loads(urllib.request.urlopen(request, timeout=60).read())["id"]
    laptop.post(f"/chats/{chat}/message", {"text": "hello"})
    until("the folder is in the state", lambda: "~/Work/website" in laptop.state()["folders"])
    had = len(chats("~/Work/website"))

    print("-- from the list")
    new_chat()
    phone.tap("other folder")
    phone.see("The phone cannot see")
    shot("f1-sheet")
    phone.tap("~/Work/website")
    phone.see("Message in website")
    shot("f2-tile")
    phone.write("Message in website", "list the files")
    phone.tap("Send")
    until("a chat runs in website", lambda: len(chats("~/Work/website")) > had)
    phone.see("website")
    phone.shot("f3-chat")

    print("-- typed")
    new_chat()
    phone.tap("other folder")
    phone.write("Path after ~/", "Projects/garden")
    phone.shot("f4-typed")
    adb("shell", "input", "keyevent", "ENTER")
    phone.last = []
    phone.see("Message in garden")
    phone.write("Message in garden", "what grows here")
    phone.tap("Send")
    until("a chat runs in garden", lambda: chats("~/Projects/garden"))

    print("-- refused")
    new_chat()
    phone.tap("other folder")
    phone.write("Path after ~/", ".ssh")
    adb("shell", "input", "keyevent", "ENTER")
    phone.last = []
    phone.see("Message in .ssh")
    phone.write("Message in .ssh", "keep this text")
    phone.tap("Send")
    phone.see("it holds keys or settings")
    phone.see("keep this text")
    shot("f5-refused")
    assert not chats("~/.ssh"), "nothing runs there"
    print("folder: all of it worked")


def new(laptop: Laptop, phone: Phone) -> None:
    print("-- usage")
    live = laptop.vault / "phone" / "resources.json"
    assert not live.exists(), "no live numbers before the page is open"
    while not phone.find("All projects"):
        phone.back()
    phone.tap("All projects")
    phone.tap(", pc ")
    phone.see("personal")
    phone.shot("n1-usage")
    until("live numbers come while the page is open", live.exists, 40)
    phone.back()

    print("-- files")
    laptop.run("101")
    report = laptop.vault / "projects" / "walk" / "reports" / "101" / "report.md"
    made = report.parent / "files"
    made.mkdir()
    picture = Path(__file__).parents[1] / "tests/fixtures/phone/reports/demo/103/1.png"
    shutil.copy(picture, made / "dates.png")
    with (made / "all-dates.bin").open("wb") as f:
        f.truncate(21 * 1024 * 1024)  # over the 20 MB a file may have
    report.write_text(report.read_text() + f"\nTest: {URL}/\n")
    read(phone, "101")
    phone.scroll_to("Send dates.png")
    phone.scroll_to("all-dates.bin")
    assert not phone.find("Send all-dates.bin"), "the big one stays on the laptop"
    copies = [p.stat().st_size for p in (laptop.vault / "phone" / "files").iterdir()]
    assert copies == [picture.stat().st_size], copies
    phone.shot("n2-files")
    phone.tap("Send dates.png")
    until("Android asks which app gets it", lambda: phone.find("Sharing") or phone.find("Share"))
    phone.shot("n3-share")
    phone.back()

    print("-- the laptop's screen")
    phone.scroll_to("no way to the laptop")  # no Tailscale on the emulator
    laptop.post("/demo/screen?project=walk&step=101")
    phone.see("the laptop shows its screen")
    phone.shot("n4-screen")
    phone.tap("the laptop shows its screen")
    until("the screen is off on the laptop", lambda: laptop.state()["screen"] is None)
    until("the line is gone", lambda: not phone.find("its screen"))
    print("new: all of it worked")


def report(laptop: Laptop, phone: Phone) -> None:
    def ask(title: str) -> None:
        phone.write("Message", f"report {title}")
        phone.tap("Send")

    print("-- a chat")
    project(phone)
    phone.write("new chat in walk", "Which dates can it read?")
    phone.tap("Send")
    phone.see("fake answer")
    assert not phone.find("report, "), "no report yet"
    ask("Dates it can read")
    phone.see("report, ")
    phone.shot("r1-chat")
    phone.tap("report, ")
    phone.see("The list, first row selected")
    phone.see("The same list, wider")
    assert not phone.find("Checked") and not phone.find("Ask changes"), "nothing to check there"
    time.sleep(1.5)  # the pictures are drawn
    phone.shot("r2-report")
    adb("shell", "settings", "put", "system", "font_scale", "1.3")
    try:
        phone.see("The list, first row selected")
        time.sleep(1.5)
        phone.shot("r3-report-large")
        phone.back()
        phone.see("report, ")
        time.sleep(1)
        phone.shot("r4-chat-large")
    finally:
        adb("shell", "settings", "put", "system", "font_scale", "1.0")
    phone.see("report, ")
    ask("Dates, second look")
    until("the new version is on its way", lambda: phone.find("report, "))
    phone.tap("report, ")
    phone.see("Dates, second look")

    print("-- a step that runs")
    (laptop.work / "slow").touch()
    laptop.post("/steps/walk/101/start")
    folder = laptop.vault / "projects" / "walk" / "reports" / "101"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "report.md").write_text("# 101 — Read the dates\n\nHalf of it works.\n")
    project(phone)
    phone.scroll_to(TITLES["101"])
    phone.tap(TITLES["101"])
    phone.tap("Open the report")
    phone.see("not finished")
    phone.see("Half of it works.")
    assert not phone.find("Checked") and not phone.find("Ask changes"), "not on Review"
    assert laptop.step("walk", "101")["state"] == "doing"
    phone.shot("r5-running-step")
    print("report: all of it worked")


def main() -> None:
    args = sys.argv[1:]
    if args[:1] == ["serve"]:
        serve(Path(args[1]), Path(args[2]))
        return
    shots = Path(args.pop(args.index("--shots") + 1)) if "--shots" in args else None
    parts = [a for a in args if a != "--shots"] or ["walk", "bad"]
    phone = Phone(shots)
    for part in parts:
        work = Path(tempfile.mkdtemp(prefix="phone-walk-"))
        laptop = Laptop(work)
        sync = Sync(laptop.vault)
        try:
            laptop.on()
            phone.fresh()
            sync.start()
            pair(phone)
            if part in ("bulk", "steer", "folder", "new", "report"):
                walks = {"bulk": bulk, "steer": steer, "folder": folder, "new": new}
                (walks | {"report": report})[part](laptop, phone)
            else:
                {"walk": walk, "bad": bad}[part](laptop, phone, sync)
        except BaseException:
            phone.shot("failed")
            raise
        finally:
            sync.on = False
            laptop.off()
            shutil.rmtree(work)
            shutil.rmtree(laptop.vault)


if __name__ == "__main__":
    main()
