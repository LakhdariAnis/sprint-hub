"""`hubd --demo`: the whole loop on built-in data. Never touches the real vault or settings."""

import json
import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import FastAPI

from hubd import install, session
from hubd.api import create_app
from hubd.carry import FakeFiles
from hubd.daemon import Hub, MergeConflict, _into_sprint
from hubd.explainer import page, refresh_weakspots, weakspots, write
from hubd.graph import FAKE_REPORT, FakeGraph
from hubd.idle import MINUTES, FakeIdle
from hubd.internship import FakeInternship
from hubd.model import DayPlan
from hubd.notify import Click, NullNotifier
from hubd.resources import FakePc
from hubd.room import FakeRam
from hubd.runners.fake import EXPLAINER, FakeRunner, fake_login
from hubd.settings import Current, Settings
from hubd.usage import FakeUsage, Limit, Limits
from hubd.vault import save_day, save_graph, save_type

# shortcut: the demo data is the test fixture, so it only runs from a source checkout.
FIXTURE = Path(__file__).parents[2] / "tests" / "fixtures" / "vault"


# Extra demo data on top of the fixture: (path under the vault, text).
EXTRA = {
    "demo-repo/sprint/103-ui.md": "# Step 103 — Show the list\n\n## Tasks\n"
    "- Draw the list\n- Sort it\n",
    "demo-repo/sprint/104-docs.md": "# Step 104 — Write the docs\n\n## Tasks\n"
    "- Write the intro\n- Add the install section\n- Link the API\n",
    "demo-repo/sprint/progress/104.md": "# Step 104\n- [x] Write the intro\n"
    "- [x] Add the install section\n- [x] Link the API\n",
    # Sprint 2 (approved) next to the fixture's sprint 1: two groups for the Project screen to fold.
    # Its 19 h run and 16 planned hours put sprint 2 over budget, for the sprint bar.
    "projects/demo/steps/201.md": "---\nstep: 201\ntitle: Tag the release\nstate: approved\n"
    "by: claude\nmodel: sonnet\nsprint: 2\nown_hours: 0.5\n---\n\n## Runs\n"
    "- 2026-10-12 09:00 · sonnet · session a1b2…c3d · 1140 min · task all\n\n"
    "## Review\nverdict: approve\ncomment:\n",
    "demo-repo/.claude/commands/sprint-201.md": "---\nmodel: sonnet\nhours: 10\n---\nTag it.\n",
    "demo-repo/.claude/commands/sprint-202.md": "---\nmodel: sonnet\nhours: 6\n---\nWrite it.\n",
    "demo-repo/.claude/commands/sprint-102.md": "---\nmodel: sonnet\nhours: 1\n---\nBuild it.\n",
    "demo-repo/.claude/commands/sprint-103.md": "---\nmodel: sonnet\nhours: 0.5\n---\nShow it.\n",
    "projects/demo/steps/202.md": "---\nstep: 202\ntitle: Write the changelog\nstate: approved\n"
    "by: claude\nmodel: sonnet\nsprint: 2\n---\n\n## Runs\n\n## Review\nverdict: approve\n"
    "comment:\n",
    "projects/notes/project.md": "---\nname: notes\nrepo: notes-repo\nmodel: sonnet\n"
    "account: personal\n"
    "workspace: 2\nmerge: manual\nreview: sprint\nclient: Demo client\npush: false\n---\n"
    "Second demo project.\n",
    # The Internship project (1002): a folder, not a repo; FakeInternship fills it.
    "projects/internship/project.md": "---\nname: Internship\npath: internship\nmodel: sonnet\n"
    "merge: manual\ntype: internship\nremote_control: false\n---\n",
    "projects/notes/steps/301.md": "---\nstep: 301\ntitle: Parse the notes\nstate: todo\n"
    "by: claude\nmodel: sonnet\nbranch: step/301-parse\ndue: 2026-10-25\n---\n\n## Runs\n\n"
    "## Review\nverdict:\ncomment:\n\n## Questions\n",
    "projects/notes/steps/302.md": "---\nstep: 302\ntitle: Search the notes\nstate: doing\n"
    "by: claude\nmodel: sonnet\nbranch: step/302-search\nneeds: [301]\n---\n\n## Runs\n"
    "- 2026-10-19 09:00 · sonnet · session 5d4c…b21 · task all\n\n## Review\nverdict:\n"
    "comment:\n\n## Questions\n",
    # Ends a bulk run's list before it (803); `needs` keeps it off Today's next list.
    "projects/notes/steps/303.md": "---\nstep: 303\ntitle: Tag the notes\nstate: todo\n"
    "by: claude\nmodel: sonnet\nbranch: step/303-tags\nneeds: [302]\n---\n\n## Runs\n\n"
    "## Review\nverdict:\ncomment:\n\n## Questions\n",
    "notes-repo/sprint/303-tags.md": "# Step 303 — Tag the notes\n\n"
    "Bulk: no — discussion: Anis picks the tag format\n\n## Tasks\n- Pick the format\n"
    "- Add the tags\n",
    "notes-repo/.claude/commands/sprint-301.md": "---\nmodel: haiku\n---\nParse the notes.\n",
    "notes-repo/sprint/301-parse.md": "# Step 301 — Parse the notes\n\n## Tasks\n"
    "- Read the files\n- Split into sections\n- Test it\n",
    "notes-repo/sprint/302-search.md": "# Step 302 — Search the notes\n\n## Tasks\n"
    "- Index the text\n- Add the query\n",
    "notes-repo/sprint/questions/302.md": "# Step 302\n"
    "- [ ] Should the search ignore case?\n- [ ] Index the note titles too?\n"
    "- [x] Plain text or regex? → plain text\n",
    "notes-repo/sprint/progress/302.md": "# Step 302\n- [x] Index the text\n- [~] Add the query\n",
}

# The `branch:` of each demo step that is not approved yet, per repo.
BRANCHES = {
    "demo-repo": ["step/102-api", "step/103-ui", "step/104-docs"],
    "notes-repo": ["step/301-parse", "step/302-search"],
}


# The project of the step that waits for room (1406): its own repo, as nothing else runs there.
WAITING = {
    "projects/site/project.md": "---\nname: site\nrepo: site-repo\nmodel: sonnet\n"
    "account: backup\n"
    "merge: manual\nreview: sprint\n---\n",
    "projects/site/steps/401.md": "---\nstep: 401\ntitle: Build the start page\nstate: todo\n"
    "by: claude\nmodel: sonnet\nsprint: 4\n---\n\n## Runs\n\n## Review\nverdict:\n"
    "comment:\n",
    "site-repo/sprint/401-page.md": "# Step 401 — Build the start page\n\n## Tasks\n"
    "- Draw the page\n- Test it\n",
}


def with_waiting() -> bool:
    """`HUBD_DEMO_ROOM=0`: no step waits for room. The e2e set it: their runs must go."""
    return os.environ.get("HUBD_DEMO_ROOM") != "0"


def demo_vault() -> Path:
    """A throwaway vault: the fixture's good projects, a second project, a git repo for each."""
    vault = Path(tempfile.mkdtemp(prefix="hubd-demo-"))
    shutil.copytree(FIXTURE, vault, dirs_exist_ok=True)
    shutil.rmtree(vault / "projects" / "broken")
    save_graph(vault / "projects" / "demo" / "project.md", True)  # its graph is FakeGraph's
    save_type(vault / "projects" / "demo" / "project.md", "ml")
    repos = dict(BRANCHES) | ({"site-repo": []} if with_waiting() else {})
    for name, text in (EXTRA | (WAITING if with_waiting() else {})).items():
        path = vault / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    (vault / "deadlines.md").write_text(demo_deadlines(date.today()))
    for name, text in demo_readmes().items():
        (vault / name).write_text(text)
    # The step files have fixed `due:` dates: date them from today, so the overdue one stays first.
    for name, days in (("projects/demo/steps/102.md", 1), ("projects/notes/steps/301.md", 5)):
        path = vault / name
        due = f"due: {date.today() + timedelta(days=days)}"
        path.write_text(re.sub(r"^due: .*$", due, path.read_text(), flags=re.M))
    for repo, branches in repos.items():
        cwd = vault / repo
        git(cwd, "init", "-q", "-b", "main")
        git(cwd, "config", "user.name", "hubd demo")  # approve's merge commit needs a name too
        git(cwd, "config", "user.email", "demo@hubd.invalid")
        (cwd / ".gitignore").write_text("sprint/\n")  # as in sprint-hub: close refuses it tracked
        git(cwd, "add", ".")
        git(cwd, "commit", "-q", "-m", "demo")
        # A bare remote main tracks, one commit behind: the night push (812) lists both repos.
        bare = vault / "remotes" / f"{repo}.git"
        git(vault, "clone", "-q", "--bare", str(cwd), str(bare))
        git(cwd, "remote", "add", "origin", str(bare))
        git(cwd, "fetch", "-q", "origin")
        git(cwd, "branch", "-q", "-u", "origin/main", "main")
        (cwd / "CHANGELOG.md").write_text("# Changelog\n\n- First demo release.\n")
        git(cwd, "add", "CHANGELOG.md")
        git(cwd, "commit", "-q", "-m", "Add the changelog")
        for branch in branches:  # one commit per step branch, so approve has something to merge
            step_id = branch.removeprefix("step/").split("-")[0]
            git(cwd, "checkout", "-q", "-b", branch)
            (cwd / f"work-{step_id}.md").write_text(f"Work of step {step_id}.\n")
            git(cwd, "add", ".")
            git(cwd, "commit", "-q", "-m", f"step {step_id}")
            git(cwd, "checkout", "-q", "main")
    if os.environ.get("HUBD_DEMO_BATCH"):
        demo_batch(vault)
    demo_review(vault)
    demo_explainer(vault)
    for plan in demo_days(date.today()):
        save_day(vault, plan)
    return vault


def demo_days(today: date) -> list[DayPlan]:
    """Today and tomorrow, one lane with me and one alone; today has Anis's time on demo."""
    lanes = (
        [("demo", "with-me", "102"), ("notes", "alone", "302")],
        [
            ("demo", "with-me", "104"),
            ("notes", "alone", "303"),
        ],
    )
    return [
        DayPlan(
            date=today + timedelta(days=n),
            projects=[{"project": p, "mode": m, "goal": g} for p, m, g in lanes[n]],
            own_time={"demo": 1} if n == 0 else {},
        )
        for n in (0, 1)
    ]


# notes' sprint 2, waiting for its review (805): (step, title, file its branch adds).
REVIEW = [
    ("201", "Read the note files", "read.py"),
    ("202", "Split notes into sections", "split.py"),
    ("203", "Write the index page", "index.md"),
    ("204", "Link the index to the sections", "index.md"),  # 203 merged first: a conflict
]


def demo_review(vault: Path) -> None:
    """Steps 201-203 of notes merged into `sprint/2` by hubd's own merge, 204 in conflict."""
    cwd, steps = vault / "notes-repo", vault / "projects" / "notes" / "steps"
    git(cwd, "branch", "sprint/2", "main")
    for step_id, _, name in REVIEW:  # all from sprint/2 as it is now, like a run started early
        git(cwd, "checkout", "-q", "-b", f"step/{step_id}-review", "sprint/2")
        (cwd / name).write_text(f"Work of step {step_id}.\n")
        git(cwd, "add", name)
        git(cwd, "commit", "-q", "-m", f"step {step_id}: {name}")
        git(cwd, "checkout", "-q", "main")
    progress = ["# Progress\n"]
    for step_id, title, name in REVIEW:
        branch = f"step/{step_id}-review"
        try:
            commit, note = _into_sprint(cwd, "sprint/2", branch), None
        except MergeConflict as exc:
            commit, note = None, f"merge conflict in {', '.join(exc.files)}"
        fields = f"sprint_commit: {commit}\n" if commit else f'sprint_note: "{note}"\n'
        (steps / f"{step_id}.md").write_text(
            f"---\nstep: {step_id}\ntitle: {title}\nstate: done\nby: claude\nmodel: sonnet\n"
            f"branch: {branch}\nsprint: 2\n{fields}---\n\n## Runs\n"
            f"- 2026-11-30 09:{step_id[1:]} · sonnet · session 9e{step_id}…a1 · 12 min"
            " · task all\n\n"
            "## Review\nverdict:\ncomment:\n\n## Questions\n"
        )
        (cwd / "sprint" / f"{step_id}-review.md").write_text(
            f"# Step {step_id} — {title}\n\n## Tasks\n- Write {name}\n- Test it\n"
        )
        (cwd / "sprint" / "progress" / f"{step_id}.md").write_text(
            f"# Step {step_id}\n- [x] Write {name}\n- [x] Test it\n"
        )
        progress.append(
            f"## 2026-11-30 — Step {step_id} built (branch {branch})\n\n"
            f"Time: 0.2 h (agent 0.2 h, Anis not recorded)\n\n- Built: `{name}`.\n"
        )
    (cwd / "sprint" / "PROGRESS.md").write_text("\n".join([progress[0], *reversed(progress[1:])]))
    # Two steps run in bulk (803): 202 logged a choice, 204 stopped on the conflict.
    (cwd / "sprint" / "bulk").mkdir()
    (cwd / "sprint" / "bulk" / "202-decisions.md").write_text(
        "- Split on `##` headings: the notes already use them.\n"
    )
    (cwd / "sprint" / "bulk" / "204-decisions.md").write_text(
        "- Linked by heading text.\nSTOPPED: merge conflict in index.md\n"
    )


def demo_batch(vault: Path) -> None:
    """`HUBD_DEMO_BATCH=1`: project `batch`: steps 1-3 approved, 4-9 todo, 8 is Bulk: no."""
    (vault / "projects" / "batch" / "steps").mkdir(parents=True)
    (vault / "batch-repo" / "sprint").mkdir(parents=True)
    (vault / "projects" / "batch" / "project.md").write_text(
        "---\nname: batch\nrepo: batch-repo\nmodel: sonnet\nmerge: manual\nreview: sprint\n---\n"
    )
    for n in range(1, 10):
        verdict = "approve" if n < 4 else ""
        (vault / "projects" / "batch" / "steps" / f"{n}.md").write_text(
            f"---\nstep: {n}\ntitle: Batch step {n}\nstate: {'approved' if n < 4 else 'todo'}\n"
            "by: claude\nmodel: sonnet\nsprint: 5\n---\n\n## Runs\n\n## Review\n"
            f"verdict: {verdict}\ncomment:\n"
        )
        no = "Bulk: no — discussion: Anis picks\n\n" if n == 8 else ""
        tasks = "".join(f"- Task {i}\n" for i in range(1, 5))
        (vault / "batch-repo" / "sprint" / f"{n}-batch.md").write_text(
            f"# Step {n} — Batch step {n}\n\n{no}## Tasks\n{tasks}"
        )
    cwd = vault / "batch-repo"
    git(cwd, "init", "-q", "-b", "main")
    git(cwd, "config", "user.name", "hubd demo")
    git(cwd, "config", "user.email", "demo@hubd.invalid")
    (cwd / ".gitignore").write_text("sprint/\n")
    git(cwd, "add", ".")
    git(cwd, "commit", "-q", "-m", "demo")


def demo_explainer(vault: Path) -> None:
    """FakeChat's page as `demo`'s explainer.md, written from HEAD, so the tab reads at start."""
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=vault / "demo-repo", capture_output=True, text=True
    ).stdout.strip()
    path = write(
        vault / "projects" / "demo", page(EXPLAINER, "ml"), "2026-11-25", head, "sonnet", 0.18
    )
    refresh_weakspots(path, weakspots(FakeGraph().graph, FAKE_REPORT))


def demo_deadlines(today: date) -> str:
    """One overdue, one today, one in 3 days, one done: dated from today so the demo never ages."""
    d = [today + timedelta(days=n) for n in (-2, 0, 3, -1)]
    return (
        "# Deadlines\n\n"
        f"- [ ] {d[0]} Compilation TP report #school\n"
        f"- [ ] {d[1]} Fraunhofer IPA application #internship\n"
        f"- [ ] {d[2]} Release notes for the demo #work [[demo/104]]\n"
        f"- [x] {d[3]} PFE topic form #school\n"
    )


def demo_readmes() -> dict[str, str]:
    """A sprint table per repo, one work and one personal sprint under way."""
    head = (
        "# Demo\n\n## Sprints\n\n"
        "| Sprint | Track | Version | Goal | Planned | Actual | Status |\n"
        "|---|---|---|---|---|---|---|\n"
    )
    demo = [
        "| 1 | personal | 0.2.0 | Show the list and serve the API | 12 h | | current |",
        "| 2 | personal | 0.2.0 | Tag the release | 16 h | 19.5 h | closed |",
        "| 3 | personal | 0.3.0 | Docs and polish | ~10 h | | planned |",
    ]
    notes = [
        "| 3 | work | 0.1.0 | Search the notes | 8 h | | current |",
        "| 4 | work | 0.2.0 | Tags and links | ~6 h | | planned |",
    ]
    return {
        "demo-repo/sprint/README.md": head + "\n".join(demo) + "\n",
        "notes-repo/sprint/README.md": head + "\n".join(notes) + "\n",
    }


def git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True)


class RecordingNotifier(NullNotifier):
    """Shows nothing, keeps what it was asked to show: e2e reads it at `GET /demo/notifications`."""

    def __init__(self) -> None:
        self.sent: list[dict[str, str]] = []

    def notify(self, title: str, body: str, on_click: Click | None = None) -> None:
        self.sent.append({"title": title, "body": body})


def demo_waiting(hub: Hub) -> None:
    """One step running and one that waits for RAM (1406): Anis is away, notes 302 runs and site
    401 is queued with no room left for it. `POST /demo/room` gives some."""
    hub.ram = FakeRam(3.1)
    hub.idle.quiet(MINUTES)
    queue = {"queue": ["401"], "running": None, "sprint": 4, "done": 0}
    # As a queue that waited already: hubd's first look puts its own reason there.
    queue["waiting"] = {"step": "401", "reason": "waiting for RAM", "since": "", "for": "ram"}
    hub.bulks["site"] = queue


def demo_settings(vault: Path) -> Settings:
    """The general folders are the demo's own: its fake Claude writes files where a chat runs."""
    places = {name: vault / "places" / name for name in Settings().places}
    for folder in places.values():
        folder.mkdir(parents=True, exist_ok=True)
    return Settings(phone=True, places={name: str(folder) for name, folder in places.items()})


def demo_home() -> Path:
    """A home of its own, beside the vault: chats in a folder (1611c) never see Anis's."""
    home = Path(tempfile.mkdtemp(prefix="hubd-demo-home-"))
    for name in ("Work/website", "Work/wordlist", "Projects/garden", "Downloads", ".ssh"):
        (home / name).mkdir(parents=True)
    session.use(Settings().folders(), home)  # its accounts too, with a login that is not real
    for account, folder in session.homes(home).items():
        chat = folder / "projects" / "-demo" / "1.jsonl"
        chat.parent.mkdir(parents=True)
        chat.write_text("{}")
        (folder / "settings.json").write_text(json.dumps(install.with_hook({})))
        fake_login(account, folder, folder if account != "claude" else home)
    return home


def demo_usage() -> FakeUsage:
    """Each colour of the bar once, and `backup` (only with `with_waiting`) is not known."""
    now = datetime.now().astimezone().replace(minute=40, second=0, microsecond=0)

    def limits(five: float, hours: int, week: float, days: int) -> Limits:
        ends = now + timedelta(hours=hours), now + timedelta(days=days)
        return {"five_hour": Limit(five, ends[0]), "week": Limit(week, ends[1])}

    return FakeUsage({"claude": limits(62, 2, 38, 3), "personal": limits(84, 1, 96, 5)})


def demo_app() -> FastAPI:
    vault = demo_vault()
    internship = FakeInternship(vault / "internship")
    home = demo_home()
    hub = Hub(
        vault,
        lambda ended: FakeRunner(ended, home=home),
        RecordingNotifier(),
        internship=internship,
        idle=FakeIdle(),
        limits_of=demo_usage(),
        home=home,
    )
    if with_waiting():
        demo_waiting(hub)

    def running() -> list[str]:
        """The sessions of the runs and chats that the made-up PC shows."""
        runs = [e.step.runs[-1].session for e in hub._on() if e.step.runs]
        return [*runs, *app.state.chats.runner.chats]

    app = create_app(
        hub,
        demo=True,
        current=Current(demo_settings(vault)),
        pc=FakePc(running),
        carrier=FakeFiles(delay=2),  # seconds, as Claude takes for a short chat
    )
    serve = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with serve(app):
            yield
        shutil.rmtree(vault, ignore_errors=True)  # each start makes its own
        shutil.rmtree(home, ignore_errors=True)

    app.router.lifespan_context = lifespan
    return app
