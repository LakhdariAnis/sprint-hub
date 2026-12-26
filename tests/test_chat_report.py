"""The report of a chat (1705): `report.md` in its folder of files."""

import os
from pathlib import Path

import pytest
from test_api_chats import until
from test_phone_chat_taps import App
from test_phone_chat_taps import app as app  # the fixture

from hubd import files, phone_files
from hubd.chats import Chat


def put(path: Path, data: bytes = b"x", at: int = 1_000) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    os.utime(path, (at, at))
    return path


def a_report(app: App, chat: Chat, text: str = "# Lists\n\n![One](1.png)\n") -> Path:
    where = files.of_chat(app.vault, chat.id)
    put(where / "1.png", b"png")
    put(where / "report.md", text.encode())
    return where


def test_none_one_and_a_new_version(app: App) -> None:
    chat = app.new("Hi", project="demo")
    url = f"/chats/{chat.id}/report"
    got = app.client.get(url)
    assert (got.status_code, got.json()["detail"]) == (404, "no report of this chat")
    assert app.client.post(f"{url}/open").status_code == 404
    where = a_report(app, chat)
    first = app.client.get(url).json()
    assert (first["source"], first["text"]) == ("report", "# Lists\n\n![One](1.png)\n")
    assert first["media"] == [{"name": "1.png", "note": None}]
    assert app.client.get(f"/chats/{chat.id}/media/1.png").content == b"png"
    put(where / "report.md", b"# Better lists\n", at=2_000)
    new = app.client.get(url).json()
    assert new["text"] == "# Better lists\n" and new["at"] > first["at"]


def test_a_chat_without_a_project_writes_one_when_asked(app: App) -> None:
    body = {"project": None, "model": "sonnet", "effort": "medium"}
    chat = app.chats.get(app.client.post("/chats", json=body).json()["id"])
    assert chat.scratch
    app.client.post(f"/chats/{chat.id}/message", json={"text": "Hi"})
    app.say(chat, "report The list, row by row")
    until(lambda: app.client.get(f"/chats/{chat.id}/report").status_code == 200)
    until(lambda: not chat.busy)
    got = app.client.get(f"/chats/{chat.id}/report").json()
    assert got["text"].startswith("# The list, row by row\n")
    assert [m["name"] for m in got["media"]] == ["1.png", "2.png"]
    assert chat.open  # not finished, not closed
    assert app.client.post(f"/chats/{chat.id}/report/open").status_code == 204


def test_media_only_from_its_own_folder(app: App) -> None:
    chat = app.new("Hi", project="demo")
    where = a_report(app, chat)
    (where / "key.png").symlink_to(put(app.vault / "secret.png", b"secret"))
    for name in ("key.png", "report.md", "..%2F..%2Fsecret.png", "none.png"):
        assert app.client.get(f"/chats/{chat.id}/media/{name}").status_code == 404
    assert app.client.get("/chats/none/report").status_code == 404
    assert app.client.get("/chats/none/media/1.png").status_code == 404


def test_what_is_in_the_report_is_not_a_file_to_send(app: App) -> None:
    chat = app.new("Hi", project="demo")
    where = files.of_chat(app.vault, chat.id)
    put(where / "logo.png"), put(where / "my plan.png"), put(where / "list.pdf")

    def names() -> set[str]:
        return {f["name"] for f in app.client.get(f"/chats/{chat.id}/files").json()}

    assert names() == {"logo.png", "my plan.png", "list.pdf"}  # no report: all of them
    a_report(app, chat, "I made logo.png.\n\n![One](1.png)\n![Plan](my%20plan.png)\n")
    assert names() == {"logo.png", "list.pdf"}


def test_claude_is_told_also_in_an_internship_chat(app: App) -> None:
    chat = app.new("Hi", project="demo")
    where = files.of_chat(app.vault, chat.id)
    rules = phone_files.chat_rules(app.hub, chat)
    assert files.report_folder_in(rules) == where
    assert files.RULES[:40] in rules
    app.hub.index.projects["demo"].type = "internship"
    assert phone_files.chat_rules(app.hub, chat) == files.report_rules(where)


def test_the_page_hears_of_it(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    chat = app.new("Hi", project="demo")
    until(lambda: not chat.busy)
    heard = []
    monkeypatch.setattr(app.hub, "emit", heard.append)
    where = a_report(app, chat)
    for path in (where, where / "report.md", where / "1.png"):
        assert app.hub._watchable(None, str(path))
    until(lambda: {"type": "chat_files", "chat": chat.id} in heard)
