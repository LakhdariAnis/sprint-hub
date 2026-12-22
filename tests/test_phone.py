"""`phone/state.json` as hubd writes it. The format itself: `test_phone_format.py`."""

import json
from datetime import datetime
from pathlib import Path

import pytest
from test_phone_format import fits_together, has_every_field

from hubd import phone
from hubd.daemon import Hub
from hubd.internship import FakeInternship
from hubd.phone import answers
from hubd.runners.fake import FakeRunner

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
    assert "already closed" in by(phone.state(hub)["sprints"], sprint=3)["why_not"]


def test_review_step_is_approved_step_by_step(hub: Hub) -> None:
    hub.index.projects["notes"].review = "step"
    sprint = phone.state(hub)["sprints"][0]
    assert (sprint["review"], sprint["branch"]) == ("step", None)
    assert sprint["why_not"]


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
