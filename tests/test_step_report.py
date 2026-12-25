import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_live import drain
from test_live_sync import until, watching

from hubd import step_report
from hubd.api import create_app
from hubd.daemon import Hub

REPORTS = Path("projects") / "demo" / "reports"


def test_the_rules_name_the_absolute_folder(vault: Path) -> None:
    where = step_report.folder(vault, "demo", "104")
    text = step_report.rules(where, "104")
    assert where.is_absolute() and where == vault / REPORTS / "104"
    assert step_report.folder_in(text) == where
    assert "# 104 — <title>" in text and "## Needs from you" in text
    assert step_report.folder_in("no rules here") is None


def test_a_reopened_chat_gets_the_rules_too(hub: Hub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hub.runner, "running", lambda session: False)

    asyncio.run(hub.reopen("demo", "103"))
    [rules] = hub.runner.rules.values()
    assert step_report.folder_in(rules) == hub.vault / REPORTS / "103"


def finished(hub: Hub, step_id: str = "104") -> Path:
    """The report folder of a step whose fake run started and ended."""

    async def main() -> None:
        await hub.start("demo", step_id)
        await asyncio.gather(*hub.runner.tasks.values())

    asyncio.run(main())
    return step_report.folder(hub.vault, "demo", step_id)


def test_the_fake_run_leaves_a_report_with_its_media(hub: Hub) -> None:
    folder = finished(hub)
    assert sorted(p.name for p in folder.iterdir()) == ["1.png", "demo.webm", "report.md"]
    text = (folder / "report.md").read_text()
    assert text.startswith("# 104 — ") and "](1.png)" in text and "](demo.webm)" in text


def test_the_report_falls_back_in_order(hub: Hub) -> None:
    sprint = hub.vault / "demo-repo" / "sprint"
    entry = "## 2026-12-01 — Step 104 built\n\n- Built: {}.\n\n## 2026-11-30 — Step 103 built\n"

    def write(path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    with TestClient(create_app(hub)) as client:

        def got() -> tuple[str, str]:
            body = client.get("/steps/demo/104/report").json()
            return body["source"], body["text"]

        assert client.get("/steps/demo/104/report").status_code == 404
        assert client.get("/steps/demo/999/report").status_code == 404
        # The weakest first: each next file wins over the ones before it.
        write(sprint / "archive" / "PROGRESS-old.md", entry.format("long ago"))
        assert got() == ("PROGRESS", "## 2026-12-01 — Step 104 built\n\n- Built: long ago.")
        write(sprint / "PROGRESS.md", entry.format("now"))
        assert got()[1].endswith("now.")
        assert client.get("/steps/demo/104/report").json()["at"] == "2026-12-01"
        write(sprint / "archive" / "sprint-1" / "reports" / "104.md", "archived")
        assert got() == ("sprint/reports", "archived")
        write(sprint / "reports" / "104.md", "live")
        assert got() == ("sprint/reports", "live")
        write(hub.vault / REPORTS / "104" / "report.md", "the report")
        assert got() == ("report", "the report")


def test_the_report_lists_its_media(hub: Hub) -> None:
    folder = finished(hub)
    (folder / "notes.txt").write_text("not media")
    moved = hub.vault / "demo-repo" / "sprint" / "archive" / "sprint-1" / "media" / "104"
    moved.mkdir(parents=True)
    (moved / "old.mp4").write_bytes(b"x")
    (moved / "demo.webm").write_bytes(b"x")  # also in the vault: that one is served
    with TestClient(create_app(hub)) as client:
        body = client.get("/steps/demo/104/report").json()
    assert body["source"] == "report" and body["at"].startswith("20")
    assert body["media"] == [
        {"name": "1.png", "note": None},
        {"name": "demo.webm", "note": None},
        {"name": "old.mp4", "note": "on the laptop only"},
    ]


def test_media_seeks_and_has_its_type(hub: Hub) -> None:
    video = (finished(hub) / "demo.webm").read_bytes()
    with TestClient(create_app(hub)) as client:
        whole = client.get("/steps/demo/104/media/demo.webm")
        part = client.get("/steps/demo/104/media/demo.webm", headers={"Range": "bytes=100-199"})
        beyond = client.get("/steps/demo/104/media/demo.webm", headers={"Range": "bytes=9999999-"})
        picture = client.get("/steps/demo/104/media/1.png")
    assert (whole.status_code, whole.content) == (200, video)
    assert whole.headers["accept-ranges"] == "bytes"
    assert whole.headers["content-type"] == "video/webm"
    assert (part.status_code, part.content) == (206, video[100:200])
    assert part.headers["content-range"] == f"bytes 100-199/{len(video)}"
    assert beyond.status_code == 416
    assert (picture.status_code, picture.headers["content-type"]) == (200, "image/png")


def test_media_never_leaves_the_folder(hub: Hub) -> None:
    folder = finished(hub)
    secret = hub.vault / "secret.png"
    secret.write_bytes(b"secret")
    (folder / "link.png").symlink_to(secret)
    (folder / "page.html").write_text("<script>")
    (folder / "sub").mkdir()
    (folder / "sub" / "2.png").write_bytes(b"x")
    (folder / "same.png").symlink_to(folder / "1.png")  # a link inside the folder is fine
    names = ["link.png", "page.html", "report.md", "sub", "sub/2.png", "none.png"]
    names += ["../../../../secret.png", "..%2F..%2F..%2F..%2Fsecret.png", "%2Fetc%2Fpasswd.png"]
    with TestClient(create_app(hub)) as client:
        got = {n: client.get(f"/steps/demo/104/media/{n}") for n in names}
        assert client.get("/steps/demo/104/media/same.png").status_code == 200
        assert client.get("/steps/demo/999/media/1.png").status_code == 404
        media = [m["name"] for m in client.get("/steps/demo/104/report").json()["media"]]
    assert {r.status_code for r in got.values()} == {404}
    assert not any(b"secret" == r.content for r in got.values())
    assert media == ["1.png", "demo.webm", "same.png"]  # never lists what it would refuse
    where = step_report.folder(hub.vault, "demo", "104")
    for name in ("../../../../secret.png", str(secret), "..", ""):  # the check itself, no URL
        assert step_report.media_file(where, name) is None


def test_a_change_in_a_report_folder_sends_an_event(hub: Hub) -> None:
    folder = step_report.folder(hub.vault, "demo", "104")
    event = {"type": "step_report", "project": "demo", "step": "104"}

    async def main() -> None:
        with hub.subscribe() as queue:

            async def seen() -> None:
                """The report's event, and nothing else: the vault is not read again for it."""
                await until(lambda: not queue.empty())
                await asyncio.sleep(0.2)  # a second write of the same save
                assert {tuple(e.items()) for e in drain(queue)} == {tuple(event.items())}

            async def body() -> None:
                await asyncio.sleep(0.3)
                # What `watch` sends when it starts, before the first report.
                (hub.vault / "deadlines.md").touch()
                await until(lambda: not queue.empty())
                await asyncio.sleep(0.2)
                drain(queue)
                folder.mkdir(parents=True)  # `reports/` is new too
                (folder / "report.md").write_text("one")
                await seen()
                (folder / "1.png").write_bytes(b"x")
                await seen()
                (folder / "1.png").unlink()
                await seen()
                (folder.parent / "sprint-1.md").write_text("client")  # the client report's own
                (folder / "x.tmp").write_text("half a file")
                await asyncio.sleep(0.4)
                assert drain(queue) == []

            await watching(hub, body)

    asyncio.run(main())


@pytest.mark.parametrize(
    ("line", "text", "opens"),
    [
        ("Test: http://127.0.0.1:5173/a?b=1", "http://127.0.0.1:5173/a?b=1", True),
        ("Test: `http://localhost:8000`  ", "http://localhost:8000", True),
        ("Test: http://[::1]:80/", "http://[::1]:80/", True),
        ("Test: `uv run hubd --demo`", "uv run hubd --demo", False),
        ("Test: https://example.com/", "https://example.com/", False),
        ("Test: http://127.0.0.1@example.com/", "http://127.0.0.1@example.com/", False),
        ("Test: http://example.com\\@localhost/", "http://example.com\\@localhost/", False),
        ("Test: http://localhost.example.com/", "http://localhost.example.com/", False),
        ("Test: http://127.0.0.1/ --no-sandbox", "http://127.0.0.1/ --no-sandbox", False),
        ("Test: file:///etc/passwd", "file:///etc/passwd", False),
        ("Test: http://[", "http://[", False),
    ],
)
def test_the_test_line(tmp_path: Path, line: str, text: str, opens: bool) -> None:
    (tmp_path / "report.md").write_text(f"# 1\n\n{line}\nTest: other\n")
    assert step_report.test(tmp_path) == {"text": text, "opens": opens}


def test_no_test_line(tmp_path: Path) -> None:
    assert step_report.test(tmp_path) is None
    (tmp_path / "report.md").write_text("# 1\n\nTest:\nA Test: here\nTest: ``\n")
    assert step_report.test(tmp_path) is None
