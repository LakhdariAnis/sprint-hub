import re
from datetime import date, datetime
from pathlib import Path

import frontmatter
import pytest
from pydantic import ValidationError

from hubd.model import Merge, Project, Review, Run, State, Step, Task, TaskState

VAULT = Path(__file__).parent / "fixtures" / "vault"
DEMO = VAULT / "projects" / "demo"


def test_project_parses() -> None:
    project = Project.model_validate(frontmatter.load(DEMO / "project.md").metadata)
    assert project == Project(
        name="demo", repo=Path("demo-repo"), model="sonnet", merge=Merge.manual
    )


def test_project_push_defaults_on() -> None:
    assert Project(name="p", model="sonnet", merge=Merge.manual).push
    assert not Project.model_validate(
        {"name": "p", "model": "sonnet", "merge": "manual", "push": False}
    ).push


@pytest.mark.parametrize("workspace", [2, 9, None])
def test_project_workspace_accepted(workspace: int | None) -> None:
    assert Project(name="p", model="sonnet", merge=Merge.manual, workspace=workspace)


@pytest.mark.parametrize("workspace", [1, 10, "x"])
def test_project_workspace_rejected(workspace: object) -> None:
    with pytest.raises(ValidationError):
        Project(name="p", model="sonnet", merge=Merge.manual, workspace=workspace)


def test_project_parallel_needs_review_sprint() -> None:
    head = {"name": "p", "model": "sonnet", "merge": "manual"}
    assert Project.model_validate(head).parallel == []
    assert Project.model_validate(head | {"parallel": []}).parallel == []
    good = Project.model_validate(head | {"parallel": [16], "review": "sprint"})
    assert good.parallel == [16]
    with pytest.raises(ValidationError, match="a parallel sprint needs `review: sprint`"):
        Project.model_validate(head | {"parallel": [16]})
    with pytest.raises(ValidationError):
        Project.model_validate(head | {"parallel": [0], "review": "sprint"})


def test_one_step_file_per_state() -> None:
    paths = sorted((DEMO / "steps").glob("*.md"))
    steps = [Step.model_validate(frontmatter.load(p).metadata) for p in paths]
    assert [s.state for s in steps] == list(State)
    assert [s.step for s in steps] == [p.stem for p in paths]


def test_step_fields() -> None:
    todo = Step.model_validate(frontmatter.load(DEMO / "steps" / "101.md").metadata)
    assert (todo.by, todo.model, todo.branch, todo.needs) == ("me", None, None, [])

    doing = Step.model_validate(frontmatter.load(DEMO / "steps" / "102.md").metadata)
    assert doing.needs == ["101"]
    assert doing.due == date(2026, 10, 24)


def test_unknown_state_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Step.model_validate({"step": "1", "title": "x", "state": "blocked"})


# Runs and Review live in the body; the section parser comes in step 104.
# These are the values of steps/104.md.
def test_run_and_review() -> None:
    run = Run.model_validate(
        {
            "started": "2026-10-14 18:00",
            "model": "haiku",
            "session": "9c3d…e12",
            "minutes": 20,
            "tokens": 300_000,
        }
    )
    assert run.started == datetime(2026, 10, 14, 18, 0)
    assert run.task == "all"

    review = Review.model_validate({"verdict": "changes", "comment": "Add the install section."})
    assert review.verdict == "changes"
    with pytest.raises(ValidationError):
        Review.model_validate({"verdict": "maybe"})


def test_repo_spec_matches_vault_step() -> None:
    step = Step.model_validate(frontmatter.load(DEMO / "steps" / "102.md").metadata)
    spec = VAULT / "demo-repo" / "sprint" / f"{step.step}-api.md"
    assert spec.read_text().splitlines()[0] == f"# Step {step.step} — {step.title}"


def test_progress_lines_parse_into_tasks() -> None:
    text = (VAULT / "demo-repo" / "sprint" / "progress" / "102.md").read_text()
    tasks = [
        Task(state=m["mark"], text=m["text"])
        for m in re.finditer(r"^- \[(?P<mark>[ ~x])\] (?P<text>.+)$", text, re.M)
    ]
    assert [t.state for t in tasks] == [TaskState.done, TaskState.doing, TaskState.todo]
    assert tasks[1].text == "Serve `/health`"


def test_project_internship_has_a_path_not_a_repo() -> None:
    meta = {"name": "Internship", "model": "sonnet", "merge": "manual", "type": "internship"}
    p = Project.model_validate({**meta, "path": "~/Projects/personal/internship"})
    assert p.type == "internship" and p.repo is None
    assert p.path == Path("~/Projects/personal/internship")


def test_project_review_defaults_to_step() -> None:
    assert Project(name="p", model="sonnet", merge=Merge.manual).review == "step"
    assert Project(name="p", model="sonnet", merge=Merge.manual, review="sprint").review == "sprint"
    with pytest.raises(ValidationError):
        Project(name="p", model="sonnet", merge=Merge.manual, review="team")


def test_project_backup_account_parses() -> None:
    meta = frontmatter.loads(
        "---\nname: p\nmodel: sonnet\nmerge: manual\naccount: backup\n---\n"
    ).metadata
    assert Project.model_validate(meta).account == "backup"
