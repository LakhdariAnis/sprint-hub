"""The client report of a work project's sprint: Claude writes it once into the vault (811a).

Kept next to the explainer prompt (660), as one file: the prompt, the write and the read.
"""

import hashlib
import json
import re
from pathlib import Path

import frontmatter
import yaml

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
    head = ["---", *(f"{k}: {'' if v is None else json.dumps(v)}" for k, v in meta.items())]
    _write_atomic(out, ("\n".join([*head, "---", body]) + "\n").encode())
    return out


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
