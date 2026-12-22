"""The report a run leaves for its step: `projects/<p>/reports/<id>/report.md` and its media.

`reports/sprint-<n>.md` in the same folder is the client report (`hubd.client_report`), not this.
"""

import re
from pathlib import Path

FOLDER = "reports"
FILE = "report.md"

# Appended to every run's system prompt; `{folder}` is absolute, the vault is not the run's repo.
RULES = """\
When the step is finished, write its report for Anis: {folder}/report.md (make the folder), its \
pictures and videos next to it. Anis reads it to check the step, often on a phone. Short, plain \
words, always these parts in this order:

# {step} — <title>

<One sentence: what Anis can do now that was not possible before.>

## What changed
<2 to 5 lines or bullets. What differs from the plan, if anything.>

## See it
![<what to look at>](1.png)
![<what to look at>](demo.mp4)

## Not checked
<What was not tested or not done. "Nothing left out." if so.>

## Needs from you
<Questions or choices, each with the recommended answer. "Nothing." if so.>

## Details
<Checks with their results, decisions taken. For whoever wants to dig.>

- 1 to 4 pictures that show the result, and a short video (under 30 s) when something moves or \
takes several keys. A step with nothing to see has no `See it` part.
- Only bare file names. Pictures under 1 MB, videos mp4 or webm, under 5 MB. Bigger originals \
stay in the project.
- No secrets, no real mails or contacts: use demo data in pictures.
"""


def folder(vault: Path, project: str, step_id: str) -> Path:
    return vault / "projects" / project / FOLDER / step_id


def rules(where: Path, step_id: str) -> str:
    return RULES.format(folder=where, step=step_id)


def folder_in(text: str) -> Path | None:
    """The folder the rules name: how FakeRunner, like Claude, learns where the report goes."""
    m = re.search(r"report for Anis: (.+)/report\.md \(make", text)
    return Path(m[1]) if m else None
