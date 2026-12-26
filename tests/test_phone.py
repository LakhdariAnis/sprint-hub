"""`phone/state.json` as hubd writes it. The format itself: `test_phone_format.py`."""

import asyncio
import json
import re
import shutil
import time
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_phone_format import ICON, fits_together, has_every_field, is_old_reports

from hubd import bulk, phone
from hubd.api import create_app
from hubd.daemon import Hub
from hubd.demo import demo_app
from hubd.icons import ICONS
from hubd.internship import FakeInternship
from hubd.model import State, TaskState
from hubd.phone import Writer, answers
from hubd.runners.fake import FakeRunner
from hubd.settings import Current, Settings
from hubd.theme import FakeTheme, OmarchyTheme, for_phone

NOW = datetime(2026, 12, 22, 14, 35, 10)
REPO = "notes-repo/sprint"

FILES = {
    "projects/notes/project.md": "---\nname: My notes\nrepo: notes-repo\nmodel: sonnet\n"
    "merge: manual\nreview: sprint\nparallel: [4]\n---\n",
    "projects/notes/steps/301.md": "---\nstep: 301\ntitle: Parse\nstate: done\nby: claude\n"
    "branch: step/301\nsprint_commit: abc\nchecked: 2026-12-22 13:00:00\n---\n\n## Runs\n"
    "- 2026-12-22 09:00 · sonnet · session a · 20 min · task all\n"
    "- 2026-12-22 10:00 · sonnet · session b · 24 min · task all\n",
    "projects/notes/steps/302.md": "---\nstep: 302\ntitle: Search\nstate: doing\nby: claude\n"
    "branch: step/302\ndue: 2026-12-23\n---\n\n## Runs\n"
    "- 2026-12-22 11:00 · sonnet · session c · 18 min · task all\n"
    "- 2026-12-22 14:10 · sonnet · session d · task all\n",
    "projects/notes/steps/303.md": "---\nstep: 303\ntitle: Export\nstate: todo\nby: claude\n"
    "needs: [302]\n---\n",
    "projects/notes/steps/300.md": "---\nstep: 300\ntitle: Old\nstate: approved\nby: me\n---\n",
    "projects/notes/steps/401.md": "---\nstep: 401\ntitle: Sync\nstate: todo\nby: claude\n---\n",
    "projects/notes/reports/301/report.md": "# 301\n",
    "projects/notes/reports/301/1.png": "x",
    "projects/notes/reports/301/demo.mp4": "x",
    f"{REPO}/progress/302.md": "# Step 302\n- [x] Index the text\n- [~] Add the query\n",
    f"{REPO}/progress/303.md": "# Step 303\n- [ ] Not started\n",
    f"{REPO}/questions/302.md": "# Step 302\n- [ ] Should the search ignore case?\n"
    "- [x] Regex? → no\n",
    f"{REPO}/README.md": "# N\n\n## Sprints\n\n| Sprint | Track | Goal | Planned | Status |\n"
    "|---|---|---|---|---|\n| 3 | work | Search | 8 h | current |\n| 4 | work | Sync | 6 h "
    "| planned |\n",
    "projects/old/project.md": "---\nname: old\nmodel: sonnet\nmerge: manual\n"
    "archived: true\n---\n",
    "projects/old/steps/101.md": "---\nstep: 101\ntitle: Gone\nstate: todo\nby: claude\n---\n",
    "projects/jobs/project.md": "---\nname: Jobs\npath: jobs\nmodel: sonnet\nmerge: manual\n"
    "type: internship\n---\n",
    "projects/jobs/steps/101.md": "---\nstep: 101\ntitle: Reply to Secret GmbH\nstate: doing\n"
    "by: claude\ndue: 2026-12-24\n---\n\n## Runs\n- 2026-12-22 14:00 · sonnet · session j"
    " · task all\n",
    "deadlines.md": "- [ ] 2026-12-20 TP report #school\n- [ ] 2026-12-25 Notes [[notes/302]]\n"
    "- [ ] 2027-03-01 Far away\n- [x] 2026-12-21 Done one\n",
    "days/2026-12-22.md": "---\ndate: 2026-12-22\nprojects:\n"
    "- {project: jobs, mode: with-me, goal: '101'}\n"
    "- {project: notes, mode: with-me, goal: '302'}\n---\n",
}


@pytest.fixture
def hub(tmp_path: Path) -> Hub:
    for name, text in FILES.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    hub = Hub(
        tmp_path,
        lambda ended: FakeRunner(ended, delay=0),
        type("Quiet", (), {"notify": lambda *_: None})(),
        internship=FakeInternship(tmp_path / "jobs"),
    )
    hub.now = lambda: NOW
    return hub


def at(text: str) -> str:
    return datetime.fromisoformat(text).astimezone().isoformat(timespec="seconds")


def by(items: list[dict], **want: object) -> dict:
    return next(x for x in items if all(x[k] == v for k, v in want.items()))


def test_the_state_has_the_format_of_the_example(hub: Hub) -> None:
    state = {"written_at": at("2026-12-22T14:35:10")} | phone.state(hub)
    has_every_field(state)
    fits_together(state)


def test_projects(hub: Hub) -> None:
    jobs, notes = phone.state(hub)["projects"]  # the archived one is not there
    assert (notes["id"], notes["name"], notes["short"]) == ("notes", "My notes", "no")
    assert (notes["lane"], notes["sprint"], notes["state"]) == ("B", 3, "needs you")
    assert notes["hours_left"] == hub.eta("notes")["hours"] > 0
    assert notes["mails"] is None
    assert (jobs["lane"], jobs["sprint"], jobs["hours_left"]) == ("@", None, None)
    mail = hub.now_view()["mail"]
    assert jobs["mails"] == {k: mail[k] for k in ("check", "send", "reply")}


def test_an_icon_from_project_md_from_the_name_or_a_folder(hub: Hub) -> None:
    def icons() -> list[str]:
        state = {"written_at": at("2026-12-22T14:35:10")} | phone.state(hub)
        assert all(ICON.fullmatch(p["icon"]) for p in state["projects"])
        return [p["icon"] for p in state["projects"]]

    assert icons() == [ICONS["briefcase"], ICONS["notes"]]  # "Jobs", "My notes"
    path = hub.vault / "projects/notes/project.md"
    text = path.read_text()
    for icon, want in (("rocket", "rocket"), ("unicorn", "notes"), ("[a, b]", "notes")):
        path.write_text(text.replace("model:", f"icon: {icon}\nmodel:"))
        asyncio.run(hub.reload(path))
        assert icons()[1] == ICONS[want]


def test_the_internship_project_shows_only_counts(hub: Hub) -> None:
    hub.asking.add("j")
    state = phone.state(hub)
    assert "Secret" not in json.dumps(state)
    parts = [*state["steps"], *state["sprints"], *state["questions"], *state["plan"][0]["lanes"]]
    assert not [x for x in parts if x["project"] == "jobs"]
    assert "jobs" not in state["plan"][0]["goals"]
    assert [n["kind"] for n in state["needs"] if n["project"] == "jobs"] == ["mail"]


def test_steps(hub: Hub) -> None:
    steps = phone.state(hub)["steps"]
    assert [s["step"] for s in steps] == ["301", "302", "303", "401"]
    done, doing, todo, _ = steps
    assert done["done_at"] == at("2026-12-22T10:24")  # the end of its last run
    assert (done["minutes"], done["checked"], done["run"]) == (44, True, None)
    assert done["report"] == {
        "path": "projects/notes/reports/301/report.md",
        "pictures": 1,
        "videos": 1,
    }
    assert (doing["run"], doing["minutes"], doing["done_at"]) == ("asks", 18, None)
    assert doing["started_at"] == at("2026-12-22T14:10")
    assert [t["state"] for t in doing["tasks"]] == ["done", "doing"]
    assert (todo["tasks"], todo["blocked"]) == ([], hub.blocked_why(hub.entry("notes", "303")))
    assert todo["blocked"].startswith("needs 302")


def about(hub: Hub, step: str = "303") -> dict | None:
    return by(phone.state(hub)["steps"], step=step)["about"]


def spec(hub: Hub, text: str) -> None:
    path = hub.vault / REPO / "303-export.md"
    path.write_text(text)
    hub.entry("notes", "303").spec = path


def test_about_says_what_a_step_will_do(hub: Hub) -> None:
    assert about(hub) is None  # no spec, and its vault file says nothing
    spec(
        hub,
        "# Step 303 — Export\n\nRead first: x\n\n## Goal\nSave a **note**\nas a `file`.\n\n"
        "## Details\n- Not this\n\n## Tasks\n1. Write [the file](a.md)\n   as Markdown\n"
        "   - a part\n     of a part\n2. [ ] Test it\n\nText after.\n\n## Done when\n- Never\n",
    )
    assert about(hub) == {
        "goal": "Save a note as a file.",
        "tasks": ["Write the file as Markdown", "Test it"],
    }
    spec(hub, "# S\n\n## Details\n- Only details\n")
    assert about(hub) == {"goal": None, "tasks": ["Only details"]}
    for started in (State.doing, State.done, State.changes):
        hub.entry("notes", "303").step.state = started
        assert about(hub) is None


def test_about_of_a_step_with_no_spec_is_from_its_vault_file(hub: Hub) -> None:
    path = hub.entry("notes", "401").path
    path.write_text(path.read_text() + "\n## Goal\nBuy a cable\n\n## Tasks\n- [ ] Go there\n")
    assert about(hub, "401") == {"goal": "Buy a cable", "tasks": ["Go there"]}


def test_a_long_about_is_cut_at_a_word(hub: Hub) -> None:
    lines = "".join(f"- {'long words ' * 30}{i}\n" for i in range(20))
    spec(hub, f"# S\n\n## Goal\n{'many words ' * 90}\n\n## Tasks\n{lines}")
    got = about(hub)
    assert got["goal"].endswith((" many…", " words…"))
    assert got["tasks"][-1] == "…"
    assert all(t.endswith((" long…", " words…")) for t in got["tasks"][:-1])
    assert 400 < len(got["goal"]) + sum(map(len, got["tasks"])) <= 600


def test_a_broken_spec_does_not_stop_the_file(hub: Hub) -> None:
    spec(hub, "")
    hub.entry("notes", "303").spec.write_bytes(b"## Goal\nCaf\xe9\n")
    assert about(hub)["goal"].startswith("Caf")
    hub.entry("notes", "303").spec.unlink()
    assert about(hub) is None


def test_a_finished_step_lists_its_tasks_only_when_one_is_open(hub: Hub) -> None:
    entry = hub.entry("notes", "302")
    entry.step.state = State.done
    assert len(by(phone.state(hub)["steps"], step="302")["tasks"]) == 2
    for task in entry.tasks:
        task.state = TaskState.done
    assert by(phone.state(hub)["steps"], step="302")["tasks"] == []


def test_run_running_and_gone(hub: Hub) -> None:
    entry = hub.entry("notes", "302")
    entry.questions = []
    assert by(phone.state(hub)["steps"], step="302")["run"] == "running"
    hub.asking.add("d")
    assert by(phone.state(hub)["steps"], step="302")["run"] == "asks"
    entry.run_gone = True
    assert by(phone.state(hub)["steps"], step="302")["run"] == "gone"


def test_sprints(hub: Hub) -> None:
    three, four = phone.state(hub)["sprints"]
    assert (three["total"], three["done"], three["checked"]) == (4, 2, 2)
    assert (three["branch"], three["base"], three["parallel"]) == ("sprint/3", "main", False)
    assert "302 is doing" in three["why_not"]
    assert four["parallel"] is True


def test_a_ready_sprint_has_no_why_not(hub: Hub) -> None:
    hub.index.steps = [
        e for e in hub.index.steps if e.project != "notes" or e.step.step in ("301", "401")
    ]
    (hub.vault / "notes-repo" / ".git").mkdir()
    assert by(phone.state(hub)["sprints"], sprint=3)["why_not"] is None
    readme = hub.vault / REPO / "README.md"
    readme.write_text(readme.read_text().replace("current", "closed"))
    assert not [s for s in phone.state(hub)["sprints"] if s["sprint"] == 3]  # old: it left


def test_review_step_is_approved_step_by_step(hub: Hub) -> None:
    hub.index.projects["notes"].review = "step"
    sprint = phone.state(hub)["sprints"][0]
    assert (sprint["review"], sprint["branch"]) == ("step", None)
    assert sprint["why_not"]


def add_done(hub: Hub, step: str, sprint: int | None, report: bool = False) -> None:
    line = "" if sprint is None else f"sprint: {sprint}\n"
    path = hub.vault / f"projects/notes/steps/{step}.md"
    path.write_text(f"---\nstep: '{step}'\ntitle: Old {step}\nstate: done\nby: claude\n{line}---\n")
    if report:
        where = hub.vault / f"projects/notes/reports/{step}/report.md"
        where.parent.mkdir(parents=True)
        where.write_text("# Old\n")


def shown_steps(hub: Hub) -> list[str]:
    state = {"written_at": at("2026-12-22T14:35:10")} | phone.state(hub)
    has_every_field(state)
    fits_together(state)
    return [s["step"] for s in state["steps"] if s["project"] == "notes"]


def test_400_old_steps_stay_out_and_nothing_changes_in_the_vault(hub: Hub) -> None:
    before = shown_steps(hub)
    table = hub.vault / REPO / "README.md"
    table.write_text(
        table.read_text().replace("| 3 | work", "| 1 | work | Old | 9 h | closed |\n| 3 | work")
    )
    for n in range(200):
        add_done(hub, f"1{n:03}", 1, report=n < 20)  # closed: also those with a report
        add_done(hub, f"2{n:03}", 2)  # not closed, no report
    add_done(hub, "2900", 2, report=True)  # he can still read and check this one
    add_done(hub, "3900", 3)  # the current sprint
    add_done(hub, "4900", 4)  # a parallel one
    add_done(hub, "x9", None)
    hub._reload_all()
    files = {p: p.read_bytes() for p in hub.vault.rglob("*") if p.is_file()}
    assert set(shown_steps(hub)) == {*before, "2900", "3900", "4900"}
    assert {p: p.read_bytes() for p in hub.vault.rglob("*") if p.is_file()} == files
    old = by(phone.state(hub)["sprints"], project="notes", sprint=2)
    assert (old["total"], old["done"]) == (201, 201)  # the hidden ones count


def test_a_sprint_that_can_be_approved_stays_whole(hub: Hub, monkeypatch) -> None:
    add_done(hub, "2001", 2)
    hub._reload_all()
    assert "2001" not in shown_steps(hub)
    monkeypatch.setattr(phone, "_why_not", lambda *_: None)
    assert "2001" in shown_steps(hub)


def test_a_step_that_needs_him_stays(hub: Hub, monkeypatch) -> None:
    add_done(hub, "2001", 2)
    hub._reload_all()
    view = hub.now_view()
    need = {"kind": "check", "project": "notes", "step": "2001", "why": "look", "since": str(NOW)}
    monkeypatch.setattr(hub, "now_view", lambda: view | {"needs": [need]})
    assert "2001" in shown_steps(hub)


def test_bulk_and_its_steps_until_the_sprint_is_closed(hub: Hub) -> None:
    add_done(hub, "2001", 2)
    add_done(hub, "2002", 2)
    hub._reload_all()
    run = {"sprint": 2, "queue": [], "ran": ["2001", "300"], "left": ["2002"]}
    run |= {"started": "2026-12-22T10:00:00", "stopped": {"step": "300", "reason": "no net"}}
    hub.bulks["notes"] = {"sprint": 3, "queue": ["303"], "past": bulk.past(run)}
    assert {"2001", "2002"} <= set(shown_steps(hub))  # no report, but he has to look at the run
    assert phone.state(hub)["bulk"] == [
        {
            "project": "notes",
            "sprint": 2,
            "state": "stopped",
            "steps": ["2001", "2002"],  # 300 is approved
            "step": None,
            "why": "no net",
            "waiting": None,
        }
    ]
    table = hub.vault / REPO / "README.md"
    table.write_text(
        table.read_text().replace("| 3 | work", "| 2 | work | Old | 9 h | closed |\n| 3 | work")
    )
    assert "2001" not in shown_steps(hub)
    assert phone.state(hub)["bulk"] == []


@pytest.mark.parametrize(
    "reason",
    [
        "waiting for RAM: needs 3 GB, 0.6 GB free for it",
        "waiting for Away: needs 6 GB, on Laptop the runs may take 4.5 GB",
        "waiting for disk space: 4 GB free, 10 GB needed (Settings)",
        "waiting for the emulator, 302 has it",
        "waiting for step 302: it runs in the same folder",
    ],
)
def test_a_waiting_run_is_told_before_any_step_started(hub: Hub, reason: str) -> None:
    waiting = {"step": "303", "reason": reason, "since": str(NOW), "for": "ram"}
    hub.bulks["notes"] = {"sprint": 3, "queue": ["303"], "waiting": waiting}
    (run,) = phone.state(hub)["bulk"]
    assert (run["state"], run["steps"], run["step"]) == ("running", ["303"], None)
    since = at("2026-12-22T14:35:10")
    assert run["waiting"] == {"step": "303", "reason": reason, "since": since}
    assert "303" not in [n["step"] for n in phone.state(hub)["needs"]]  # nothing for Anis
    hub.bulks["notes"]["stopped"] = {"step": "303", "reason": "no"}
    assert phone.state(hub)["bulk"] == []


def test_needs_and_questions(hub: Hub) -> None:
    state = phone.state(hub)
    need = by(state["needs"], kind="question")
    assert (need["step"], need["sprint"]) == ("302", 3)
    assert need["since"] == at("2026-12-22T14:35:10")
    (question,) = state["questions"]  # the answered one is not there
    assert question["text"] == need["text"] == "Should the search ignore case?"
    assert question["options"] == ["Yes", "No"]


def test_deadlines(hub: Hub) -> None:
    found = phone.state(hub)["deadlines"]
    assert [(d["date"], d["tick"], d["link"]) for d in found] == [
        ("2026-12-20", True, None),
        ("2026-12-23", False, "notes/302"),  # its `due:`
        ("2026-12-25", True, "notes/302"),
    ]


def test_plan(hub: Hub) -> None:
    today, tomorrow = phone.state(hub)["plan"]
    assert (today["date"], tomorrow["date"]) == ("2026-12-22", "2026-12-23")
    assert today["lanes"] == [
        {"project": "notes", "mode": "with-me", "goal": "302", "title": "Search"}
    ]
    assert today["goals"] == tomorrow["goals"] == {"notes": ["302", "303"]}
    assert today["started"] is False
    hub.day_run = {
        "date": "2026-12-22",
        "lanes": {"notes": {"mode": "with-me", "goal": "302", "next": None, "stopped": None}},
    }
    assert [d["started"] for d in phone.state(hub)["plan"]] == [True, False]


@pytest.mark.parametrize(
    ("text", "options", "recommended"),
    [
        ("Should it ignore case?", ["Yes", "No"], None),
        ("Should it ignore case? (recommended: yes, as grep -i)", ["Yes", "No"], "Yes"),
        ("The step makes one file per day. OK? Recommended: No.", ["Yes", "No"], "No"),
        ("Is it now or never?", [], None),
        (
            "Out: `drafts/` or `old/`? (recommended: `drafts/`)",
            ["`drafts/`", "`old/`"],
            "`drafts/`",
        ),
        ("Which: `a`, `b`, or `c`?", ["`a`", "`b`", "`c`"], None),
        ("How stiff should it hold? Recommended: 40 %.", [], None),
        ("Should it stay? No one uses it.", [], None),
    ],
)
def test_answers(text: str, options: list[str], recommended: str | None) -> None:
    assert answers(text) == {"options": options, "recommended": recommended}


# The writer, on a clock the test moves


class Clock:
    def __init__(self, hub: Hub, on: bool = True):
        self.t, self.hub, self.on = 1000.0, hub, on
        hub.clock = lambda: self.t
        self.writer = Writer(hub, lambda: self.on)
        self.writes: list[float] = []
        write = self.writer._write

        def counted(new: dict) -> None:
            self.writes.append(self.t)
            write(new)

        self.writer._write = counted

    def run(self, seconds: int) -> None:
        async def ticks() -> None:
            for _ in range(seconds):
                self.t += 1
                await self.writer.tick()

        asyncio.run(ticks())


@pytest.fixture
def clock(hub: Hub) -> Clock:
    """Its first write is done and long ago."""
    clock = Clock(hub)
    clock.run(20)
    assert len(clock.writes) == 1
    clock.writes.clear()
    return clock


def change(hub: Hub, title: str) -> None:
    hub.entry("notes", "302").step.title = title
    hub.emit({"type": "reload"})


def written(hub: Hub) -> dict:
    return json.loads((hub.vault / "phone" / "state.json").read_text())


def test_ten_changes_in_a_second_are_one_write(clock: Clock, hub: Hub) -> None:
    for n in range(5):
        change(hub, f"Title {n}")
    clock.run(1)
    for n in range(5, 10):
        change(hub, f"Title {n}")
    clock.run(20)
    assert len(clock.writes) == 1
    assert by(written(hub)["steps"], step="302")["title"] == "Title 9"
    has_every_field(written(hub))


def test_changes_all_the_time_write_every_5_seconds(clock: Clock, hub: Hub) -> None:
    for n in range(30):
        change(hub, f"Title {n}")
        clock.run(1)
    gaps = [b - a for a, b in zip(clock.writes, clock.writes[1:], strict=False)]
    assert min(gaps) >= 5
    assert len(clock.writes) >= 5


def test_no_change_no_write_but_written_at_every_5_minutes(clock: Clock, hub: Hub) -> None:
    path = hub.vault / "phone" / "state.json"
    before = path.read_bytes()
    hub.emit({"type": "reload"})  # an event that changes nothing the phone shows
    clock.run(60)
    assert clock.writes == []
    assert path.read_bytes() == before
    hub.now = lambda: NOW + timedelta(minutes=5)
    clock.run(300)
    assert len(clock.writes) == 1
    assert written(hub)["written_at"] == at("2026-12-22T14:40:10")


def test_off_writes_nothing(hub: Hub) -> None:
    clock = Clock(hub, on=False)
    change(hub, "New")
    clock.run(400)
    assert clock.writes == []
    assert not (hub.vault / "phone").exists()
    clock.on = True
    clock.run(3)
    assert len(clock.writes) == 1


def test_an_error_is_logged_once_and_the_change_is_written_later(
    clock: Clock, hub: Hub, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    good = phone.state
    monkeypatch.setattr(phone, "state", lambda _: 1 / 0)
    change(hub, "New")
    clock.run(30)
    assert len(caplog.records) == 1
    monkeypatch.setattr(phone, "state", good)
    clock.run(6)
    assert by(written(hub)["steps"], step="302")["title"] == "New"


def test_nobody_reads_half_a_file_and_the_watcher_ignores_it(hub: Hub) -> None:
    Writer(hub, lambda: True)._write(phone.state(hub))
    folder = hub.vault / "phone"
    assert [p.name for p in folder.iterdir()] == ["state.json"]  # no `.tmp` left
    for name in ("", "state.json", "state.json.x.tmp", "state.sync-conflict-1.json", "a.md"):
        assert not hub._watchable(None, str(folder / name))
    assert hub._watchable(None, str(hub.vault / "deadlines.md"))


def test_hubd_writes_it_only_with_the_setting(hub: Hub) -> None:
    path = hub.vault / "phone" / "state.json"
    with TestClient(create_app(hub)):
        time.sleep(0.2)
    assert not path.exists()
    with TestClient(create_app(hub, current=Current(Settings(phone=True)))):
        wait(path.exists)


THEME = (Path(__file__).parent / "fixtures" / "theme" / "colors.toml").read_text()
LIGHT = THEME.replace('"#020800"', '"#fafafa"').replace('mode = "dark"', 'mode = "light"')


def test_a_theme_change_writes_the_file_again(hub: Hub, tmp_path: Path) -> None:
    current = tmp_path / "current"
    (current / "theme").mkdir(parents=True)
    (current / "theme" / "colors.toml").write_text(THEME)
    source = OmarchyTheme(current / "theme" / "colors.toml")
    path = hub.vault / "phone" / "state.json"
    on = Current(Settings(phone=True))
    with TestClient(create_app(hub, current=on, theme=source)):
        wait(path.exists)
        assert written(hub)["theme"]["mode"] == "dark"
        assert written(hub)["theme"]["colors"]["bg"] == "#020800"
        has_every_field(written(hub))
        time.sleep(0.3)  # let the watcher start
        # as omarchy-theme-set does: a new folder takes the place of the old one
        (current / "next-theme").mkdir()
        (current / "next-theme" / "colors.toml").write_text(LIGHT)
        shutil.rmtree(current / "theme")
        (current / "next-theme").rename(current / "theme")
        wait(lambda: (written(hub)["theme"] or {}).get("mode") == "light")
        assert written(hub)["theme"]["colors"]["bg"] == "#fafafa"
        has_every_field(written(hub))


def test_a_theme_that_is_missing_broken_or_not_complete(tmp_path: Path) -> None:
    path = tmp_path / "colors.toml"
    assert for_phone(OmarchyTheme(path)) is None
    path.write_text("background = \n")
    assert for_phone(OmarchyTheme(path)) is None
    path.write_text(re.sub(r"(?m)^red .*$", "", LIGHT))
    theme = for_phone(OmarchyTheme(path))
    assert (theme["mode"], theme["colors"]["r"]) == ("light", "#e67e80")  # as in theme.css


def wait(done, seconds: float = 20) -> None:  # noqa: ANN001
    end = time.monotonic() + seconds
    while not done():
        assert time.monotonic() < end
        time.sleep(0.05)


@pytest.mark.parametrize("states", [list(State)[:4], [State.todo]], ids=["mixed", "todo"])
def test_under_100_kb_with_15_projects_and_40_open_steps(
    tmp_path: Path, states: list[State]
) -> None:
    """Long texts everywhere: 40 open steps, ten tasks each, two questions, a deadline, a plan."""
    today = date(2026, 12, 22)
    for p in range(15):
        folder, sprint = tmp_path / f"projects/project-{p:02}", tmp_path / f"repo-{p}/sprint"
        for d in (folder / "steps", sprint / "progress", sprint / "questions"):
            d.mkdir(parents=True)
        (folder / "project.md").write_text(
            f"---\nname: Project number {p:02}\nrepo: repo-{p}\nmodel: sonnet\nmerge: manual\n"
            "review: sprint\n---\n"
        )
    for n in range(40):
        p, step = n % 15, str(101 + n)
        state = states[n % len(states)]
        run = "- 2026-12-22 09:00 · sonnet · session s · 20 min · task all\n"
        (tmp_path / f"projects/project-{p:02}/steps/{step}.md").write_text(
            f"---\nstep: {step}\ntitle: {'A long title of a step ' * 3}\nstate: {state}\n"
            f"by: claude\ndue: {today}\n---\n\n## Runs\n{run}"
        )
        sprint = tmp_path / f"repo-{p}/sprint"
        (sprint / f"{step}-long.md").write_text(
            f"# S\n\n## Goal\n{'A goal in many words ' * 20}\n\n## Tasks\n"
            + f"- {'A long line of the step file ' * 9}\n" * 9
        )
        (sprint / f"progress/{step}.md").write_text(
            "".join(f"- [ ] {'A long line of the checklist ' * 4}{i}\n" for i in range(10))
        )
        (sprint / f"questions/{step}.md").write_text(
            "".join(f"- [ ] {'A long question that Anis has to answer ' * 5}{i}?\n" for i in "ab")
        )
    hub = Hub(tmp_path, lambda ended: FakeRunner(ended, delay=0), None)
    hub.now = lambda: NOW
    begin = time.perf_counter()
    state = phone.state(hub)
    assert time.perf_counter() - begin < 1  # it is built on the event loop
    assert (len(state["projects"]), len(state["steps"])) == (15, 40)
    todo = [s for s in state["steps"] if s["state"] == "todo"]
    assert todo and all(len(json.dumps(s["about"])) > 500 for s in todo)
    Writer(hub, lambda: True)._write(state | {"theme": for_phone(FakeTheme())})
    path = tmp_path / "phone" / "state.json"
    assert path.stat().st_size < phone.LIMIT
    kept = [s["about"] for s in json.loads(path.read_text())["steps"] if s["state"] == "todo"]
    assert all(kept) if states == [State.todo] else any(kept)
    assert all(s["about"] for s in todo)  # `Writer.last` is compared with the next state


def test_a_file_that_is_too_big_loses_the_last_abouts_first() -> None:
    def step(project: str) -> dict:
        about = {"goal": "x" * 100, "tasks": []}
        return {"project": project, "state": "todo", "about": about}

    none = {"project": "b", "state": "todo", "about": None}
    steps = [step("a"), step("a"), step("a"), step("b"), none]
    kept = [bool(s["about"]) for s in phone._fit(steps, 150)]
    assert kept == [True, False, False, True, False]
    assert not any(s["about"] for s in phone._fit(steps, 10_000))


def finished(day: int) -> dict:
    return {
        "project": "a",
        "state": "done",
        "about": None,
        "tasks": [{"text": "x" * 100, "state": "todo"}],
        "report": {"path": "r" * 50, "pictures": 1, "videos": 0},
        "started_at": None,
        "done_at": f"2026-12-{day:02}T10:00:00+01:00",
    }


def test_then_the_finished_steps_done_longest_ago_lose_their_checklist() -> None:
    steps = [finished(9), finished(3), finished(5)]
    kept = phone._fit(steps, 250)
    assert [bool(s["tasks"]) for s in kept] == [True, False, False]
    assert [bool(s["report"]) for s in kept] == [True, False, False]
    assert all(s["tasks"] for s in steps)


def test_what_is_left_out_is_logged_once_and_no_chat_goes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    hub = Hub(tmp_path, lambda ended: FakeRunner(ended, delay=0), None)
    writer, path = Writer(hub, lambda: True), tmp_path / "phone" / "state.json"
    monkeypatch.setattr(phone, "LIMIT", 300)
    new = {"steps": [finished(1)], "chats": [{"chat": "c" * 400}]}
    writer._write(new)
    writer._write(new)
    assert [r.message for r in caplog.records] == [
        "phone: state.json over 0 KB: left out `about` of 0 steps, checklist and report of 1 "
        "finished ones, and it is still too big"
    ]
    assert json.loads(path.read_text())["chats"] == new["chats"]


@pytest.fixture
def demo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    monkeypatch.setattr(phone, "TICK", 0.05)
    monkeypatch.setattr(phone, "EVERY", 0.1)
    with TestClient(demo_app()) as client:
        yield client


def test_old_reports_in_their_own_file(clock: Clock, hub: Hub) -> None:
    folder = hub.vault / "phone" / "reports"
    assert not folder.exists()  # 300 is approved but has no report
    ends = {"2001": "2026-12-20 10:00", "2002": "2026-12-21 10:00", "2003": "2026-12-19 10:00"}
    for step in ("2000", *ends, "300"):
        add_done(hub, step, 2, report=True)
        path = hub.vault / f"projects/notes/steps/{step}.md"
        text = path.read_text().replace("state: done", "state: approved")
        if step in ends:
            text += f"\n## Runs\n- {ends[step]} · sonnet · session s · 5 min · task all\n"
        path.write_text(text)
    for project in ("jobs", "old"):  # the internship one, and an archived one
        path = hub.vault / f"projects/{project}/steps/101.md"
        path.write_text(re.sub("state: .*", "state: approved", path.read_text()))
        report = hub.vault / f"projects/{project}/reports/101/report.md"
        report.parent.mkdir(parents=True)
        report.write_text("# Secret GmbH\n")
    hub._reload_all()
    clock.run(10)
    assert [p.name for p in folder.iterdir()] == ["notes.json"]
    file = json.loads((folder / "notes.json").read_text())
    is_old_reports(file)
    assert [r["step"] for r in file["reports"]] == ["2002", "2001", "2003", "2000", "300"]
    assert "2002" not in shown_steps(hub)

    before = (folder / "notes.json").stat().st_mtime_ns
    clock.run(600)  # `state.json` is written again meanwhile
    change(hub, "x")
    clock.run(10)
    assert (folder / "notes.json").stat().st_mtime_ns == before
    hub.index.projects["notes"].type = "internship"
    hub.emit({"type": "reload"})
    clock.run(10)
    assert list(folder.iterdir()) == []


def test_a_link_in_place_of_the_reports_folder_is_left_alone(
    clock: Clock, hub: Hub, tmp_path: Path
) -> None:
    other = tmp_path / "other"
    other.mkdir()
    (other / "mine.json").write_text("{}")
    (hub.vault / "phone" / "reports").symlink_to(other)
    clock.writer.reports = None
    change(hub, "x")
    clock.run(10)
    assert [p.name for p in other.iterdir()] == ["mine.json"]


def test_a_closed_sprint_never_approved_keeps_its_reports(hub: Hub) -> None:
    add_done(hub, "2001", 2, report=True)
    hub._reload_all()
    assert phone.old_reports(hub) == {}  # it is still in the lists
    table = hub.vault / REPO / "README.md"
    table.write_text(
        table.read_text().replace("| 3 | work", "| 2 | work | Old | 9 h | closed |\n| 3 | work")
    )
    assert "2001" not in shown_steps(hub)
    assert [r["step"] for r in phone.old_reports(hub)["notes"]] == ["2001"]


def test_the_demo_file_follows_a_run(demo: TestClient) -> None:
    vault = Path(demo.get("/health").json()["vault"])
    path = vault / "phone" / "state.json"
    wait(path.exists)

    def step() -> dict:
        return by(json.loads(path.read_text())["steps"], project="demo", step="104")

    has_every_field(json.loads(path.read_text()))
    assert step()["run"] is None
    demo.post("/steps/demo/104/start")
    seen: list[tuple] = []

    def follow() -> bool:
        s = step()
        now = (s["state"], s["run"], sum(t["state"] == "done" for t in s["tasks"]))
        if now not in seen:
            seen.append(now)
        return s["state"] == "done" and s["report"] is not None

    wait(follow)
    assert any(s[:2] == ("doing", "running") for s in seen)
    assert len({s[2] for s in seen if s[0] == "doing"}) > 1  # the checklist moves
    assert step()["done_at"]
    assert step()["report"]["videos"] == 1


def test_a_bulk_run_of_the_demo_ends_in_the_file(demo: TestClient) -> None:
    path = Path(demo.get("/health").json()["vault"]) / "phone" / "state.json"
    wait(path.exists)
    assert demo.post("/projects/notes/bulk", json={"count": 1}).json()["queued"] == ["301"]
    seen: list[str] = []

    def ended() -> bool:
        runs = [r for r in json.loads(path.read_text())["bulk"] if r["project"] == "notes"]
        if runs and runs[0]["state"] not in seen:
            seen.append(runs[0]["state"])
        return "done" in seen

    wait(ended)
    assert seen == ["running", "done"]
    state = json.loads(path.read_text())
    has_every_field(state)
    fits_together(state)
    assert by(state["bulk"], project="notes")["steps"] == ["301"]


def test_what_can_start_and_stop(hub: Hub) -> None:
    write_spec = hub.vault / REPO / "401-sync.md"
    write_spec.write_text("# Step 401\n\nBulk: no — Anis picks\n")
    hub.entry("notes", "401").spec = write_spec
    state = phone.state(hub)
    three, four = state["sprints"]
    assert (three["busy"], three["bulk_no"]) == ("302", None)
    assert (four["busy"], four["bulk_no"]) == (None, None)  # parallel: a folder of its own
    assert (three["needs"], three["with_me"]) == ({"303": ["302"]}, {})
    assert (four["needs"], four["with_me"]) == ({}, {"401": "Anis picks"})
    hub.index.projects["notes"].model = "haiku"
    hub.entry("notes", "303").step.model = None
    three = phone.state(hub)["sprints"][0]
    assert list(three["models"]) == ["303"]  # the others run or are done
    assert three["models"]["303"] == "haiku"
    hub.entry("notes", "302").run_gone = True  # it stopped there: its work is in the folder
    hub.bulks["notes"] = {"sprint": 3, "queue": ["303"], "running": None}
    state = phone.state(hub)
    assert (state["sprints"][0]["busy"], by(state["steps"], step="302")["run"]) == ("302", "gone")
    assert "has a bulk run going" in state["sprints"][0]["bulk_no"]
    hub.index.projects["notes"].review = "step"
    assert phone.state(hub)["sprints"][0]["bulk_no"] == "bulk needs review: sprint"


def test_every_row_of_the_sprint_table_is_named(hub: Hub) -> None:
    table = hub.vault / REPO / "README.md"
    later = f"| 9 | work | {'Much to do ' * 20}| 9 h | planned |\n| 3 | work"
    table.write_text(table.read_text().replace("| 3 | work", later))
    projects = {p["id"]: p for p in phone.state(hub)["projects"]}
    row = next(r for r in projects["notes"]["all_sprints"] if r["sprint"] == 9)
    assert row["closed"] is False and len(row["goal"]) <= 80 and row["goal"].endswith("…")
    assert 3 in [r["sprint"] for r in projects["notes"]["all_sprints"]]
    assert projects["jobs"]["all_sprints"] == []  # the internship one: goals can name companies
