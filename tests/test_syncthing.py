import json
import os
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from hubd import syncthing

CONFIG = {
    "devices": [{"deviceID": "ME", "name": "laptop"}, {"deviceID": "PHONE", "name": "pixel"}],
    "folders": [{"path": "/v/Hub/", "devices": [{"deviceID": "ME"}, {"deviceID": "PHONE"}]}],
}


class Fake(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        ok = self.headers["X-API-Key"] == "k3y"
        body = {"/rest/config": CONFIG, "/rest/system/status": {"myID": "ME"}}[self.path]
        self.send_response(200 if ok else 403)
        self.end_headers()
        self.wfile.write(json.dumps(body if ok else {}).encode())

    def log_message(self, *_: object) -> None:
        pass


def config_xml(tmp_path: Path, address: str, key: str = "k3y") -> list[Path]:
    (tmp_path / "config.xml").write_text(
        f"<configuration><gui><address>{address}</address><apikey>{key}</apikey></gui></configuration>"
    )
    return [tmp_path]


def test_fetch_reads_key_and_folders(tmp_path: Path) -> None:
    server = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    dirs = config_xml(tmp_path, f"127.0.0.1:{server.server_port}")
    assert syncthing.fetch(dirs) == {
        "me": "ME",
        "devices": {"ME": "laptop", "PHONE": "pixel"},
        "folders": {"/v/Hub": ["ME", "PHONE"]},
    }
    with pytest.raises(syncthing.Unreachable):  # wrong key: 403
        syncthing.fetch(config_xml(tmp_path, f"127.0.0.1:{server.server_port}", "bad"))
    server.shutdown()


def test_late_chats(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    now = time.time()
    # file -> seconds since it changed, and since the change Syncthing knows of (None: no copy)
    chats = {
        "chats/a/same.json": (300, 300),
        "chats/a/old.json": (300, 3000),
        "chats/a/just.json": (20, 3000),  # its watcher may still be waiting
        "chats/b/none.json": (300, None),
        "chats/b/new.json": (5, None),
        "free-chats/same.json": (300, 300),
        "free-chats/old.json": (300, 3000),
    }
    vault, known = tmp_path / "Hub", {"a": [], "b": [], "free-chats": []}
    for name, (changed, seen) in chats.items():
        path = vault / "phone" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
        os.utime(path, (now - changed, now - changed))
        if seen:
            at = datetime.fromtimestamp(now - seen).astimezone().isoformat()
            known[path.parent.name].append(
                {"name": path.name, "modTime": at.replace("+", "123+")}
            )  # 9 digits
    a, b, free = [
        {"name": p, "children": files} if files else {"name": p} for p, files in known.items()
    ]
    tree = [{"name": "chats", "children": [a, b]}, free, {"name": "x", "modTime": "2026-12-22"}]
    config = {"folders": [{"id": "h 1", "path": f"{vault}/", "devices": []}]}
    answers = {"/rest/config": config, "/rest/db/browse?folder=h+1&prefix=phone": tree}

    class Browse(Fake):
        def do_GET(self) -> None:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(answers[self.path]).encode())

    server = HTTPServer(("127.0.0.1", 0), Browse)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    dirs = config_xml(tmp_path, f"127.0.0.1:{server.server_port}")
    assert syncthing.late_chats(vault, now, dirs) == [
        "chats/a/old.json",
        "chats/b/none.json",
        "free-chats/old.json",
    ]
    config["folders"] = []
    with pytest.raises(syncthing.Unreachable):  # not a folder of Syncthing
        syncthing.late_chats(vault, now, dirs)
    server.shutdown()
    assert syncthing.late_chats(tmp_path, now, []) == []  # no chats: nothing is asked


def test_fetch_unreachable(tmp_path: Path) -> None:
    with pytest.raises(syncthing.Unreachable):  # no config.xml
        syncthing.fetch([tmp_path])
    with pytest.raises(syncthing.Unreachable):  # nothing listens
        syncthing.fetch(config_xml(tmp_path, "127.0.0.1:1"))


def test_stignore_written_once(tmp_path: Path) -> None:
    assert syncthing.ensure_stignore(tmp_path)
    assert ".obsidian/workspace*" in (tmp_path / ".stignore").read_text()
    (tmp_path / ".stignore").write_text("mine\n")
    assert syncthing.ensure_stignore(tmp_path)  # the needed lines are added, mine stays
    assert (tmp_path / ".stignore").read_text() == "mine\n\n" + "\n".join(syncthing.NEEDED) + "\n"
    assert not syncthing.ensure_stignore(tmp_path)


def test_conflicts_listed(tmp_path: Path) -> None:
    (tmp_path / "projects" / "a").mkdir(parents=True)
    (tmp_path / "projects" / "a" / "101.sync-conflict-20260101-120000-ABCDEFG.md").write_text("x")
    (tmp_path / "deadlines.sync-conflict-20260101-120000-ABCDEFG.md").write_text("x")
    (tmp_path / ".trash").mkdir()
    (tmp_path / ".trash" / "old.sync-conflict-1.md").write_text("x")
    (tmp_path / "deadlines.md").write_text("x")
    assert syncthing.conflicts(tmp_path) == [
        "deadlines.sync-conflict-20260101-120000-ABCDEFG.md",
        "projects/a/101.sync-conflict-20260101-120000-ABCDEFG.md",
    ]


def test_conflicts_never_walks_git(tmp_path: Path) -> None:
    """1117: every page read asks for this; a repo's `.git` in the vault made it slow."""
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "x.sync-conflict-20261116-120000-ABC").touch()
    assert syncthing.conflicts(tmp_path) == []
