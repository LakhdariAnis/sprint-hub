"""The report a run leaves for its step: `projects/<p>/reports/<id>/report.md` and its media.

`reports/sprint-<n>.md` in the same folder is the client report (`hubd.client_report`), not this.
"""

import filecmp
import os
import re
import shutil
from contextlib import suppress
from datetime import datetime
from itertools import count
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from hubd.context import _entries
from hubd.vault import _write_atomic, live_file

FOLDER = "reports"
FILE = "report.md"
VIDEOS = {".mp4": "video/mp4", ".webm": "video/webm"}
MEDIA = {  # the only files the media route serves, and as what
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    **VIDEOS,
}
ON_LAPTOP = "on the laptop only"  # a video of a closed sprint: not in the vault any more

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
- Only when Anis has to choose between designs, add `## Pick one` after `See it`: 2 to 4 options, \
each a `### <name>` line, then its picture `![](a.png)`, then one line about it. He picks on the \
phone and the pick comes as a message: then make it, and take the part out of the report.
- Only when Anis can try the result on the PC, a line of its own at the end of `What changed`: \
`Test: ` and the address to open (`http://127.0.0.1:<port>/…`), or the command to type. He can try \
it from his phone. An address opens by itself, a command never does.
- No secrets, no real mails or contacts: use demo data in pictures.
- When Anis asks for the report before the step is finished, write it then too, with what is \
there. It does not finish the step, and the one at the end replaces it.
"""

_SHOWN = re.compile(r"!\[[^\]]*\]\((?:<([^>\n]+)>|([^)\s]+))")
_TEST = re.compile(r"^Test:[ \t]+(\S.*?)[ \t]*$", re.M)


def folder(vault: Path, project: str, step_id: str) -> Path:
    return vault / "projects" / project / FOLDER / step_id


def rules(where: Path, step_id: str) -> str:
    return RULES.format(folder=where, step=step_id)


def folder_in(text: str) -> Path | None:
    """The folder the rules name: how FakeRunner, like Claude, learns where the report goes."""
    m = re.search(r"report for Anis: (.+)/report\.md \(make", text)
    return Path(m[1]) if m else None


def read(where: Path, repo: Path | None, step_id: str) -> dict | None:
    """The step's report as the API gives it, None when there is none.

    `source` says which: `report` (the vault), `sprint/reports` (the repo or its archive), then
    `PROGRESS` (the step's entries, newest first).
    """
    path = where / FILE
    source = "report"
    if not path.is_file() and repo:
        archived = sorted((repo / "sprint").glob(f"archive/**/reports/{step_id}.md"))
        path = live_file(repo, "reports", step_id) or next(iter(archived), path)
        source = "sprint/reports"
    if path.is_file():
        text = path.read_text(errors="replace")
        at = datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds")
    elif entries := _progress(repo, step_id) if repo else []:
        source, text = "PROGRESS", "\n\n".join(entries)
        at = m[1] if (m := re.match(r"## (\d{4}-\d{2}-\d{2})\b", text)) else None
    else:
        return None
    return {"source": source, "text": text, "at": at, "media": _media(where, repo, step_id)}


def shown(text: str) -> set[str]:
    """The names of the pictures and videos that a report shows."""
    return {unquote(a or b) for a, b in _SHOWN.findall(text)}


def test(where: Path) -> dict | None:
    """What the report's `Test:` line names: `text`, and `opens`: it is an address on this PC.

    Only that opens by itself: the vault is synced, so another app on the phone can write here."""
    try:
        found = _TEST.search((where / FILE).read_text(errors="replace"))
    except OSError:
        return None
    if not found or not (text := found[1].strip("`").strip()):
        return None
    return {"text": text[:300], "opens": len(text) <= 300 and _here(text)}


def _here(text: str) -> bool:
    if not re.fullmatch(r"https?://[!-~]+", text) or "\\" in text:  # `\\`: browsers read it as `/`
        return False
    try:
        url = urlsplit(text)
        return url.hostname in ("127.0.0.1", "localhost", "::1") and "@" not in url.netloc
    except ValueError:
        return False


def _progress(repo: Path, step_id: str) -> list[str]:
    """The step's entries in `sprint/PROGRESS.md`, else in an archived one."""
    sprint = repo / "sprint"
    for path in (sprint / "PROGRESS.md", *sorted(sprint.glob("archive/**/PROGRESS*.md"))):
        if path.is_file() and (
            found := _entries(path.read_text(errors="replace"), {step_id.lower()})
        ):
            return found
    return []


def _media(where: Path, repo: Path | None, step_id: str) -> list[dict]:
    """The report's media files; `note` is set on one that the media route cannot serve."""
    here = set(media_names(where))
    moved = (repo / "sprint").glob(f"archive/*/media/{step_id}/*") if repo else ()
    gone = {p.name for p in moved if p.suffix.lower() in VIDEOS and p.is_file()} - here
    return [{"name": n, "note": ON_LAPTOP if n in gone else None} for n in sorted(here | gone)]


def media_names(where: Path) -> list[str]:
    """Every name `media_file` accepts. Only a link is resolved: the phone's file asks this for
    hundreds of reports at a time."""
    try:
        with os.scandir(where) as files:
            return [
                f.name
                for f in files
                if os.path.splitext(f.name)[1].lower() in MEDIA
                and (media_file(where, f.name) if f.is_symlink() else f.is_file())
            ]
    except FileNotFoundError:
        return []


def media_file(where: Path, name: str) -> Path | None:
    """The media file `name` of the folder; None for another kind, a path, or a link out of it."""
    if Path(name).name != name or Path(name).suffix.lower() not in MEDIA:
        return None
    path = (where / name).resolve()
    return path if path.is_file() and path.parent == where.resolve() else None


def videos(where: Path) -> list[Path]:
    """The videos in the folder itself; a link is not one, what it points to is not the report's."""
    return sorted(
        p
        for p in where.glob("*")
        if p.suffix.lower() in VIDEOS and p.is_file() and not p.is_symlink()
    )


def swap(video: Path, small: Path, was: os.stat_result) -> bool:
    """Put `small` (an mp4) in the place of `video`; `report.md` still points to it.

    `was`: the video's stat before ffmpeg read it. False: it changed or went since, nothing done.
    """
    try:
        now = video.stat()
    except FileNotFoundError:
        return False
    if (now.st_mtime_ns, now.st_size) != (was.st_mtime_ns, was.st_size):
        return False
    if video.suffix.lower() == ".mp4":
        _write_atomic(video, small.read_bytes())
        return True
    # A webm becomes an mp4: a new name, in the report before the old file goes.
    names = (f"{video.stem}{f'-{n}' if n else ''}.mp4" for n in count())
    new = next(p for name in names if not (p := video.with_name(name)).exists())
    _write_atomic(new, small.read_bytes())
    report = video.with_name(FILE)
    if report.is_file():
        text = report.read_bytes().decode(errors="surrogateescape")
        for old, name in ((video.name, new.name), (quote(video.name), quote(new.name))):
            text = re.sub(rf"(?<![\w.%-]){re.escape(old)}(?![\w-])", lambda _, n=name: n, text)
        _write_atomic(report, text.encode(errors="surrogateescape"))
    video.unlink()
    return True


def to_laptop(where: Path, repo: Path, number: int, step_id: str) -> list[str]:
    """Move the folder's videos to the repo's archive of sprint `number`; text and pictures stay.

    Never deletes: the vault's file goes only once its copy reads the same. Returns what failed.
    """
    failed = []
    target = repo / "sprint" / "archive" / f"sprint-{number}" / "media" / step_id
    for video in videos(where):
        new = target / video.name
        part = target / f"{video.name}.tmp"
        try:
            target.mkdir(parents=True, exist_ok=True)
            if not new.exists():
                shutil.copy2(video, part)
                os.replace(part, new)
            if not filecmp.cmp(video, new, shallow=False):
                raise OSError(f"{new} is another file")
            video.unlink()
        except OSError as exc:
            with suppress(OSError):
                part.unlink(missing_ok=True)  # half a copy, the video itself is still there
            failed.append(f"{video.name}: {exc}")
    return failed
