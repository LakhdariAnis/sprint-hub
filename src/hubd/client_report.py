"""The client report of a work project's sprint: Claude writes it once into the vault (811a).

Kept next to the explainer prompt (660), as one file: the prompt, the write and the read.
"""

import asyncio
import hashlib
import json
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path

import frontmatter
import yaml

from hubd.explainer import Explainers, _Job
from hubd.states import InvalidTransition
from hubd.vault import _write_atomic

HEAD = "Write the client report of sprint"  # FakeChat knows the report turn by it
FOLDER = "reports"  # `projects/<p>/reports/sprint-<n>.md` in the vault
DONE = ("done", "approved")  # a step in another state moves on: the "Next" line


def path(folder: Path, number: int) -> Path:
    """The report of sprint `number`; `folder` is the project's vault folder."""
    return folder / FOLDER / f"sprint-{number}.md"


def prompt(client: str, number: int, review: dict) -> str:
    """The fixed report prompt: `review` is the sprint review (805), its diffs are left out."""
    steps = []
    for s in review["steps"]:
        hours = "not recorded" if s["hours"] is None else f"{s['hours']} h"
        steps += [
            f"### {s['title']} (internal id {s['step']}, {s['state']}, {hours})",
            s["report"].strip() or "(no report)",
            "",
        ]
    moving = [s["title"] for s in review["steps"] if s["state"] not in DONE]
    return "\n".join(
        [
            f"{HEAD} {number} for {client}: a short markdown summary of what this sprint "
            "delivered, for the client to read. Everything you need is below: read no file, "
            "write no file and run nothing.",
            "",
            "Answer with the report only, as plain markdown (no frontmatter, no preamble):",
            f"- a `# ` title with the client's name and the sprint, e.g. `# {client}: sprint "
            f"{number}`;",
            "- what was done for the client, in their words: what they can now do or what "
            "changed for them, not how it was built;",
            "- never a step id, branch, commit or file name, and no hours or time spent;",
            "- last, one line `**Next:** …` from the steps still open below, in the client's "
            "words; with none open, `**Next:** the next sprint is being planned.`",
            "Plain words, short sentences, no jargon. Never invent a result the reports do "
            "not give.",
            "",
            "## Steps of the sprint (internal notes)",
            "",
            *steps,
            "## Still open (the Next line)",
            "",
            *([f"- {t}" for t in moving] or ["- none"]),
            "",
            "## Files changed (git diff --stat)",
            "",
            "```",
            review["stat"].strip() or "(no change)",
            "```",
        ]
    )


def _sha(body: str) -> str:
    return hashlib.sha256(body.strip().encode()).hexdigest()


def write(
    folder: Path, number: int, body: str, written: str, model: str | None, cost: float | None
) -> Path:
    """`reports/sprint-<n>.md`, frontmatter first; `sha` is what `edited` checks against."""
    out = path(folder, number)
    out.parent.mkdir(parents=True, exist_ok=True)
    body = body.strip()
    if m := re.search(r"(?m)^# ", body):  # a stray line of preamble before the title goes
        body = body[m.start() :]
    meta = {"written": written, "model": model, "cost": cost, "sha": _sha(body)}
    return _dump(out, meta, body)


def _dump(out: Path, meta: dict, body: str) -> Path:
    head = ["---", *(f"{k}: {'' if v is None else json.dumps(v)}" for k, v in meta.items())]
    _write_atomic(out, ("\n".join([*head, "---", body]) + "\n").encode())
    return out


def save(file: Path, text: str) -> None:
    """Anis's edit: the text changes, the frontmatter stays, so `sha` no longer matches (edited)."""
    _dump(file, dict(frontmatter.load(file).metadata), text.strip())


def read(file: Path) -> dict:
    """The report as the API gives it; `edited`: its text is not the one hubd wrote."""
    try:
        post = frontmatter.load(file)
    except (ValueError, yaml.YAMLError):  # a broken frontmatter: Anis edited it
        return {"text": file.read_text(errors="replace"), "written_at": None, "edited": True,
                "model": None, "cost": None}  # fmt: skip
    return {
        "text": post.content,
        "written_at": post.get("written"),
        "edited": post.get("sha") != _sha(post.content),
        "model": post.get("model"),
        "cost": post.get("cost"),
    }


class Reports(Explainers):
    """One headless Claude turn per client report, one at a time per project. It reads nothing:
    the prompt holds the sprint review. Events: `report_started`, `_progress`, `_done`, `_failed`.
    """

    name = "report"

    def start(
        self,
        project: str,
        number: int,
        repo: Path,
        folder: Path,
        model: str,
        client: str,
        review: dict,
        account: str = "claude",
    ) -> None:
        """Write `folder/reports/sprint-<n>.md` in the background. InvalidTransition: one runs."""
        if project in self.tasks:
            raise InvalidTransition(f"a client report of {project} is being written")
        chat_id = str(uuid.uuid4())
        self.jobs[chat_id] = job = _Job(project, None)
        ask = prompt(client, number, review)
        run = self._write(chat_id, job, number, repo, folder, model, account, ask)
        self.tasks[project] = asyncio.create_task(run)

    async def _write(
        self,
        chat_id: str,
        job: _Job,
        number: int,
        repo: Path,
        folder: Path,
        model: str,
        account: str,
        ask: str,
    ) -> None:
        about = {"project": job.project, "sprint": number}
        self.emit({"type": "report_started", **about})
        try:
            text = await self._answer(chat_id, job, repo, model, None, account, ask, **about)
            if text is None:
                return
            written = datetime.now(UTC).isoformat(timespec="seconds")
            cost = job.end.get("cost_usd")
            out = await asyncio.to_thread(
                write, folder, number, text, written, job.end.get("model"), cost
            )
            self.emit({"type": "report_done", **about, "path": str(out), "cost_usd": cost})
        finally:
            await self.runner.close(chat_id)
            del self.jobs[chat_id], self.tasks[job.project]
