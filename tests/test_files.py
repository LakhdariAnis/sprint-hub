"""The files Claude made for Anis (1608): what goes to the phone, and what Claude is told."""

import asyncio
import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_api_chats import until
from test_phone import hub as hub  # the fixture: `notes`, an archived `old`, the internship `jobs`
from test_phone_chat_taps import App
from test_phone_chat_taps import app as app  # the fixture
from test_phone_format import is_files

from hubd import files, phone_files, syncthing
from hubd.api import create_app
from hubd.daemon import Hub

STEP = Path("projects/notes/reports/301/files")


def put(path: Path, data: bytes = b"x", at: int = 1_000) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    os.utime(path, (at, at))
    return path


def sync(hub: Hub, keep: phone_files.PhoneFiles | None = None) -> list[dict]:
    keep = keep or phone_files.PhoneFiles(hub)
    keep.at = -phone_files.EVERY
    asyncio.run(keep.tick())
    assert keep.error == ""
    data = json.loads((hub.vault / "phone/files.json").read_text())
    is_files(data)
    copies = {p.name for p in (hub.vault / "phone/files").iterdir()}
    assert copies == {Path(f["path"]).name for f in data["files"] if f["path"]}
    return data["files"]


def test_a_file_goes_and_follows_its_folder(hub: Hub) -> None:
    keep = phone_files.PhoneFiles(hub)
    assert sync(hub, keep) == []  # the folder is there before the first file
    path = put(hub.vault / STEP / "Bericht für Müller.pdf", b"one")
    [got] = sync(hub, keep)
    assert (got["project"], got["step"], got["chat"]) == ("notes", "301", None)
    assert (got["name"], got["size"], got["why"]) == (path.name, 3, None)
    copy = hub.vault / got["path"]
    assert copy.read_bytes() == b"one"
    was = copy.stat().st_ino
    sync(hub, keep)
    assert copy.stat().st_ino == was  # not written again: Syncthing has nothing to do
    put(path, b"three", at=2_000)
    [new] = sync(hub)  # also by a hubd that just started
    assert (new["path"], new["size"]) == (got["path"], 5)
    assert copy.read_bytes() == b"three"
    path.unlink()
    assert sync(hub, keep) == [] and not copy.exists()


def test_links_and_half_files_never_go(hub: Hub, tmp_path_factory: pytest.TempPathFactory) -> None:
    out = tmp_path_factory.mktemp("home")
    secret = put(out / "key.txt", b"secret")
    where = hub.vault / STEP
    where.mkdir(parents=True)
    (where / "key.txt").symlink_to(secret)
    for name in (".env", "a.pdf.tmp", "deep/code.py"):
        put(where / name)
    put(where / "empty.txt", b"")
    assert sync(hub) == []
    # nor through a folder that is a link
    other = hub.vault / "projects/notes/reports/302"
    other.mkdir(parents=True)
    (other / "files").symlink_to(out)
    assert sync(hub) == []
    assert files.find(hub.vault, other / "files", "key.txt") is None
    assert files.find(hub.vault, where, "../301/files/key.txt") is None


def test_a_link_that_came_after_the_look(hub: Hub) -> None:
    path = put(hub.vault / STEP / "a.txt")
    [made] = files.made(hub.vault, path.parent)
    path.unlink()
    path.symlink_to(put(hub.vault / "secret.txt"))
    to = hub.vault / "copy"
    assert not phone_files._copy(made, to) and not to.exists()


def test_the_limits(hub: Hub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(files, "EACH", 10)
    monkeypatch.setattr(phone_files, "ALL", 15)
    where = hub.vault / STEP
    put(where / "big.mp4", b"x" * 11, at=5_000)
    put(where / "new.pdf", b"x" * 10, at=4_000)
    put(where / "old.pdf", b"x" * 10, at=3_000)
    put(where / "small.txt", b"x" * 5, at=2_000)
    got = {f["name"]: f["why"] for f in sync(hub)}
    assert got == {
        "big.mp4": files.TOO_BIG,
        "new.pdf": None,
        "old.pdf": phone_files.NO_ROOM,
        "small.txt": None,
    }
    with TestClient(create_app(hub)) as client:  # the PC says the same
        rows = client.get("/steps/notes/301/files").json()
        assert {f["name"]: f["why"] for f in rows} == got
        assert client.get("/steps/notes/301/files/big.mp4").content == b"x" * 11


def test_two_with_the_same_name(hub: Hub) -> None:
    put(hub.vault / STEP / "report.pdf", b"one")
    put(hub.vault / STEP / "Report.pdf", b"upper")
    put(hub.vault / "projects/notes/reports/302/files/report.pdf", b"two!")
    got = {(f["step"], f["name"]): (hub.vault / f["path"]).read_bytes() for f in sync(hub)}
    assert got == {
        ("301", "report.pdf"): b"one",
        ("301", "Report.pdf"): b"upper",
        ("302", "report.pdf"): b"two!",
    }


def test_nothing_of_the_internship_or_an_archived_project(hub: Hub) -> None:
    for project in ("jobs", "old"):
        put(hub.vault / f"projects/{project}/reports/101/files/letter.pdf")
    assert sync(hub) == []
    assert files.RULES[:40] not in hub._rules(hub.entry("jobs", "101"))
    rules = hub._rules(hub.entry("notes", "302"))
    assert f"{hub.vault}/projects/notes/reports/302/files/" in rules
    assert rules.index("report for Anis") < rules.index(files.RULES[:40])


def test_syncthing_leaves_the_folders_before_the_first_copy(hub: Hub) -> None:
    (hub.vault / ".stignore").write_text("mine\n")
    sync(hub)
    assert syncthing.missing_ignores(hub.vault) == []
    assert (hub.vault / ".stignore").read_text().startswith("mine\n")


def test_what_the_pc_opens(hub: Hub) -> None:
    where = hub.vault / STEP
    put(where / "a.pdf"), put(where / "page.html", b"<script>1</script>")
    with TestClient(create_app(hub)) as client:
        pdf, page = (client.get(f"/steps/notes/301/files/{n}") for n in ("a.pdf", "page.html"))
        assert pdf.headers["content-type"] == "application/pdf"
        assert pdf.headers["content-disposition"].startswith("inline")
        assert page.headers["content-type"] == "application/octet-stream"
        assert page.headers["content-disposition"].startswith("attachment")
        assert client.get("/steps/notes/301/files/none.pdf").status_code == 404
        assert client.get("/steps/notes/999/files").status_code == 404
        assert client.get("/chats/none/files").status_code == 404


def test_a_chat_is_told_its_own_folder(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(phone_files, "EVERY", 0.05)
    told = {}
    opened = app.chats.runner.open

    async def spy(chat_id: str, *args: object) -> None:
        told[chat_id] = args[3]
        await opened(chat_id, *args)

    monkeypatch.setattr(app.chats.runner, "open", spy)
    chat = app.new("Hi", project="demo")
    where = files.of_chat(app.vault, chat.id)
    assert chat.system in told[chat.id] and str(where) in told[chat.id]
    put(where / "ideas.txt", b"ideas")
    listing = app.vault / "phone/files.json"
    until(lambda: json.loads(listing.read_text())["files"])
    [got] = json.loads(listing.read_text())["files"]
    assert (got["project"], got["step"], got["chat"]) == ("demo", None, chat.id)
    assert [f["name"] for f in app.client.get(f"/chats/{chat.id}/files").json()] == ["ideas.txt"]
    assert app.client.get(f"/chats/{chat.id}/files/ideas.txt").content == b"ideas"
    project = app.vault / "projects/demo/project.md"
    project.write_text(project.read_text().replace("---\n", "---\ntype: internship\n", 1))
    until(lambda: files.RULES[:40] not in phone_files.chat_rules(app.hub, chat))
    until(lambda: not json.loads(listing.read_text())["files"])
