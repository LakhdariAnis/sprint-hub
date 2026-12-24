"""Pictures from the phone (1513): what hubd takes, how long it waits, and what Claude gets."""

import asyncio
import hashlib
import os
import time
from datetime import timedelta
from pathlib import Path

import pytest
import test_phone_chat_taps
import test_phone_inbox
from test_api_chats import until
from test_phone_chat_taps import DONE, NEW, App
from test_phone_free_chats import file as chat_file
from test_phone_inbox import Phone
from test_transcript_said import me

from hubd import messages, pictures
from hubd.phone_inbox import COMING, FRESH, MAX_PICTURE, NEVER_CAME, chat_id
from hubd.runners.chat import ClaudeChat
from hubd.runners.claude import ClaudeCodeRunner
from hubd.transcript import Said, read_claude

app = test_phone_chat_taps.app  # serves; chats without a step
phone = test_phone_inbox.app  # only the phone's side; messages to steps

JPG = b"\xff\xd8\xff\xe0" + b"a photo" * 50
PNG = b"\x89PNG\r\n\x1a\n" + b"a screenshot" * 50
WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"smaller" * 50
WAITS = ("waiting", COMING)


def name(n: int, ext: str = "jpg") -> str:
    return f"{n:032x}.{ext}"


def signed(name: str, data: bytes) -> dict:
    return {"name": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def comes(app: App | Phone, name: str, data: bytes) -> Path:
    """Syncthing brings a picture: whole, with a rename."""
    path = app.hub.vault / "phone" / "pictures" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.with_suffix(".tmp").write_bytes(data)
    path.with_suffix(".tmp").rename(path)
    app.hub.tapped = True
    return path


def kept(app: App | Phone) -> list[bytes]:
    return [p.read_bytes() for p in sorted(app.hub.pictures.glob("*/*"))]


def write(phone: Phone, *files: dict, step: str = "102") -> str:
    return phone.tap("message", step, text="Look", pictures=[*files])


def later(phone: Phone, **ago: float) -> None:
    now = phone.hub.now() + timedelta(**ago)
    phone.hub.now = lambda: now
    phone.hub.tapped = True
    phone.tick()


# One picture


@pytest.mark.parametrize(("data", "kind"), [(JPG, "jpg"), (PNG, "png"), (WEBP, "webp")])
def test_the_content_says_what_it_is(tmp_path: Path, data: bytes, kind: str) -> None:
    (tmp_path / "x.jpg").write_bytes(data)
    seen = signed("x", data)
    assert pictures.read(tmp_path / "x.jpg", seen["size"], seen["sha256"]) == data
    [path] = pictures.keep(tmp_path / "kept", "c", "20261224T100000Z-00000001", [data])
    assert path.suffix == f".{kind}" and path.read_bytes() == data
    assert path.stat().st_mode & 0o777 == 0o600
    assert pictures.OURS.fullmatch(pictures.url(str(path)).removeprefix("/pictures/"))


@pytest.mark.parametrize("data", [b"just text\n" * 9, b"<svg/>", b"GIF89a..", b"RIFF1234WAVEfmt "])
def test_anything_else_called_jpg_is_not_taken(tmp_path: Path, data: bytes) -> None:
    (tmp_path / "x.jpg").write_bytes(data)
    with pytest.raises(pictures.Bad, match="not a JPEG, PNG or WebP"):
        pictures.read(tmp_path / "x.jpg", len(data), hashlib.sha256(data).hexdigest())


def test_a_link_a_folder_and_a_pipe_are_not_taken(tmp_path: Path) -> None:
    real, seen = tmp_path / "real.jpg", signed("", JPG)
    real.write_bytes(JPG)
    link, folder, pipe = (tmp_path / f"{n}.jpg" for n in ("link", "folder", "pipe"))
    link.symlink_to(real)
    folder.mkdir()
    os.mkfifo(pipe)
    for path in (link, folder, pipe):
        with pytest.raises(pictures.Bad, match="not a normal file"):
            pictures.read(path, seen["size"], seen["sha256"])
    link.unlink()
    link.symlink_to(tmp_path / "nowhere")
    with pytest.raises(pictures.Bad, match="not a normal file"):
        pictures.read(link, seen["size"], seen["sha256"])


# With its tap


def test_the_pictures_are_there_first(phone: Phone) -> None:
    files = [signed(name(1), JPG), signed(name(2), PNG)]  # the second one's name lies
    paths = [comes(phone, name(1), JPG), comes(phone, name(2), PNG)]
    tap = write(phone, *files)
    phone.tick()
    assert phone.ack(tap) == ("waiting", None)  # for Claude
    message = phone.hub.messages[tap]
    assert [Path(p).name for p in message["pictures"]] == [f"{tap}-1.jpg", f"{tap}-2.png"]
    assert kept(phone) == [JPG, PNG]
    assert not any(p.exists() for p in paths) and phone.waiting() == []
    told = messages.whole(message)
    assert told.startswith(f"Look\n\n{messages.PICTURES}\n/") and message["pictures"][1] in told
    assert messages.split(told) == ("Look", message["pictures"])


@pytest.mark.parametrize(
    "data", [JPG[:-1], JPG[:-1] + b"!", JPG + b"!", b"x"], ids=str.split("cut other more text")
)
def test_another_file_than_he_signed_for(phone: Phone, data: bytes) -> None:
    path = comes(phone, name(1), data)
    tap = write(phone, signed(name(1), JPG))
    phone.tick()
    assert phone.ack(tap) == ("refused", "a picture is not the one you sent: send it again")
    assert (phone.hub.messages, kept(phone), path.exists()) == ({}, [], False)


def test_too_big(phone: Phone) -> None:
    big = JPG + b"x" * (MAX_PICTURE - len(JPG))
    comes(phone, name(1), big)
    tap = write(phone, signed(name(1), big))
    phone.tick()
    assert phone.ack(tap) == ("waiting", None)  # 3 MB is still fine
    comes(phone, name(2), big + b"x")
    tap = write(phone, signed(name(2), big + b"x"))
    phone.tick()
    assert phone.ack(tap) == ("refused", "`pictures.0.size` has a wrong value")
    comes(phone, name(3), big + b"x")  # or the tap lies about it
    tap = write(phone, signed(name(3), big))
    phone.tick()
    assert phone.ack(tap)[0] == "refused" and len(kept(phone)) == 1


def test_text_called_jpg_and_a_link(phone: Phone) -> None:
    comes(phone, name(1), b"ls -la")
    tap = write(phone, signed(name(1), b"ls -la"))
    phone.tick()
    assert phone.ack(tap) == ("refused", "a picture is not a JPEG, PNG or WebP")
    secret = phone.hub.vault / "secret.jpg"
    secret.write_bytes(JPG)
    link = phone.hub.vault / "phone" / "pictures" / name(2)
    link.symlink_to(secret)
    tap = write(phone, signed(name(2), JPG))
    phone.tick()
    assert phone.ack(tap) == ("refused", "a picture is not a normal file")
    assert secret.read_bytes() == JPG and not link.is_symlink() and kept(phone) == []


def test_the_folder_is_a_link(phone: Phone, tmp_path: Path) -> None:
    other = tmp_path / "other"
    other.mkdir()
    (other / name(1)).write_bytes(JPG)
    (phone.hub.vault / "phone").mkdir(exist_ok=True)
    (phone.hub.vault / "phone" / "pictures").symlink_to(other)
    tap = write(phone, signed(name(1), JPG))
    phone.tick()
    assert phone.ack(tap) == ("refused", "phone/pictures is a link on the laptop")
    later(phone, days=40)
    assert (other / name(1)).read_bytes() == JPG


# The tap is there first


def test_the_message_waits_for_all_its_pictures(phone: Phone) -> None:
    comes(phone, name(1), JPG)
    tap = write(phone, signed(name(1), JPG), signed(name(2), PNG))
    phone.tick()
    assert phone.ack(tap) == WAITS
    assert phone.waiting() == [] and phone.hub.messages == {}  # its file is not needed any more
    later(phone, minutes=20)
    assert phone.ack(tap) == WAITS and phone.hub.messages == {}
    phone.restart()
    phone.hub.tapped = True
    phone.tick()
    assert phone.ack(tap) == WAITS
    comes(phone, name(2), PNG)
    phone.tick()
    assert phone.ack(tap) == ("waiting", None)  # for Claude now
    assert [*phone.hub.messages] == [tap] and len(kept(phone)) == 2


def test_a_picture_that_never_comes(phone: Phone) -> None:
    comes(phone, name(1), JPG)
    tap = write(phone, signed(name(1), JPG), signed(name(2), PNG))
    phone.tick()
    later(phone, seconds=FRESH.total_seconds() - 5)
    assert phone.ack(tap) == WAITS
    later(phone, seconds=10)
    assert phone.ack(tap) == ("refused", NEVER_CAME)
    comes(phone, name(2), PNG)
    phone.tick()
    assert phone.ack(tap) == ("refused", NEVER_CAME)
    assert phone.hub.messages == {} and kept(phone) == []


def test_it_looks_by_itself(phone: Phone) -> None:
    """The watcher saw nothing, and 30 minutes go by without a change."""
    clock = [1000.0]
    phone.hub.clock = lambda: clock[0]
    tap = write(phone, signed(name(1), JPG))
    phone.tick()
    now = phone.hub.now() + FRESH + timedelta(seconds=1)
    phone.hub.now = lambda: now
    for _ in range(2):
        clock[0] += 6
        phone.tick()
    assert phone.ack(tap) == ("refused", NEVER_CAME)


def test_something_new_is_never_done_after_30_minutes(phone: Phone) -> None:
    fields = NEW | {"project": "demo", "text": "Look", "pictures": [signed(name(1), JPG)]}
    made = (phone.hub.now().astimezone() - timedelta(minutes=20)).isoformat()
    tap = phone.tap("new_chat", **fields, made_at=made)
    phone.tick()
    assert phone.ack(tap) == WAITS
    later(phone, minutes=11)
    assert phone.ack(tap) == ("refused", NEVER_CAME)


def test_hubd_killed_when_the_picture_came(phone: Phone, monkeypatch) -> None:
    tap = write(phone, signed(name(1), JPG))
    phone.tick()
    comes(phone, name(1), JPG)

    async def killed(*_: object) -> None:
        raise test_phone_inbox.Killed

    with monkeypatch.context() as m, pytest.raises(test_phone_inbox.Killed):
        m.setattr(phone.hub, "message", killed)
        phone.tick()
    phone.restart()
    phone.tick()
    assert phone.ack(tap) == ("waiting", None)
    assert [*phone.hub.messages] == [tap] and kept(phone) == [JPG]


def test_a_stop_ends_what_waits(phone: Phone, monkeypatch) -> None:
    async def stop(*_: object, **__: object) -> None: ...

    monkeypatch.setattr(phone.hub, "stop", stop)
    monkeypatch.setattr(phone.hub, "bulk_stop", stop)
    file = signed(name(1), JPG)
    first = write(phone, file)
    other = write(phone, file, step="103")
    phone.tap("stop_step", "102")
    after = write(phone, file)
    phone.tick()
    stopped = ("refused", "you stopped Claude before its pictures came")
    assert [phone.ack(t) for t in (first, other, after)] == [stopped, WAITS, WAITS]
    sprint = phone.hub.entry("demo", "102").step.sprint
    phone.tap("stop_bulk", sprint=sprint, running="finish")
    phone.tick()
    assert phone.ack(after) == WAITS
    phone.tap("stop_bulk", sprint=sprint, running="stop")
    phone.tick()
    assert phone.ack(after) == stopped


# What goes


def test_pictures_nobody_signed_for_go_after_a_day(phone: Phone) -> None:
    stray = comes(phone, name(1), JPG)
    odd = comes(phone, "notes.txt", b"x")
    syncing = comes(phone, ".syncthing.x.jpg", b"x")
    wanted = comes(phone, name(2), JPG)
    later(phone, hours=23)
    assert stray.exists()
    write(phone, signed(name(2), JPG), signed(name(3), JPG))
    phone.tick()
    now = phone.hub.now() + timedelta(hours=2)
    phone.hub.now = lambda: now
    phone.writer.inbox.tidy()
    assert [p.exists() for p in (stray, odd, syncing, wanted)] == [False, False, True, True]


def test_hubds_own_go_after_30_days(phone: Phone) -> None:
    comes(phone, name(1), JPG)
    write(phone, signed(name(1), JPG))
    phone.tick()
    [path] = phone.hub.pictures.glob("*/*")
    later(phone, days=29)
    phone.writer.inbox.tidy()
    assert path.exists()
    later(phone, days=2)
    phone.writer.inbox.tidy()
    assert not path.parent.exists()


# Chats without a step


def test_a_chat_with_pictures(app: App) -> None:
    data = [JPG, WEBP]
    files = [signed(name(n, "webp"), d) for n, d in enumerate(data)]
    tap = app.put("new_chat", **NEW | {"place": "personal", "text": "", "pictures": files})
    assert app.ack(tap) == WAITS
    assert app.chats.chats == {}
    for n, d in enumerate(data):  # the watcher sees it: `tapped` is not set here
        path = app.vault / "phone" / "pictures" / name(n, "webp")
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(d)
    until(lambda: app.ack(tap) == DONE)
    chat = app.chats.get(chat_id(tap))
    [turn] = chat.turns
    assert (turn["text"], chat.title, len(turn["pictures"])) == ("", "Pictures", 2)
    got = [app.client.get(url) for url in turn["pictures"]]
    assert [r.content for r in got] == data
    assert [r.headers["content-type"] for r in got] == ["image/jpeg", "image/webp"]
    assert app.client.get(f"/chats/{chat.id}").json()["turns"][0]["pictures"] == turn["pictures"]
    until(lambda: len(chat_file(app, chat.id)["messages"]) == 2)
    first = chat_file(app, chat.id)["messages"][0]
    assert (first["from"], first["text"], first["action"], first["pictures"]) == ("me", "", tap, 2)
    until(lambda: not chat.busy)
    comes(app, name(3), PNG)
    assert app.tap("chat_message", chat=chat.id, text="This", pictures=[signed(name(3), PNG)])
    assert app.hub.pictures.parent == app.tmp / "state"  # not in the vault
    assert chat.turns[-1]["text"] == "This" and len(chat.turns[-1]["pictures"]) == 1


def test_the_page_gets_only_pictures(app: App) -> None:
    folder = app.hub.pictures / ("0" * 32)
    folder.mkdir(parents=True)
    (folder / "x.jpg").write_bytes(JPG)
    (app.hub.pictures.parent / "phone.jpg").write_bytes(JPG)
    for path in ("0" * 32 + "/x.jpg", "../phone.jpg", "%2e%2e/phone.jpg", "0" * 32 + "/gone.png"):
        assert app.client.get(f"/pictures/{path}").status_code == 404


def test_a_stopped_chat_stays_stopped(app: App) -> None:
    chat = app.new("stall", place="personal")
    until(lambda: chat.busy)
    waits = app.put("chat_message", chat=chat.id, text="Look", pictures=[signed(name(1), JPG)])
    assert app.ack(waits) == WAITS
    assert app.tap("stop_chat", chat=chat.id) == DONE
    until(lambda: app.ack(waits)[0] == "refused")
    comes(app, name(1), JPG)
    time.sleep(0.2)
    assert not app.chats.live(chat.id) and len(chat.turns) == 1


# What Claude gets


def test_read_back_from_claudes_file(tmp_path: Path) -> None:
    paths = [f"/state/pictures/{'0' * 32}/20261224T100000Z-00000001-{n}.png" for n in (1, 2)]
    path = tmp_path / "-x" / "abc.jsonl"
    path.parent.mkdir()
    told = [messages.whole({"text": t, "pictures": paths}) for t in ("Look\n\nhere", "")]
    path.write_text(me(told[0]) + me(told[1]) + me("Only words"))
    said = Said(path, 9)
    said.read()
    seen = [(m["text"], m["pictures"]) for m in said.messages]
    assert seen == [("Look\n\nhere", 2), ("", 2), ("Only words", 0)]
    turns = read_claude("abc", tmp_path)
    assert [t["text"] for t in turns] == ["Look\n\nhere", "", "Only words"]
    assert turns[0]["pictures"] == [pictures.url(p) for p in paths]
    assert "pictures" not in turns[2]


def test_long_texts_with_pictures_go_one_by_one() -> None:
    paths = ["/" + "x" * 200] * 4
    waiting = [{"text": "a" * 4000, "pictures": paths}, {"text": "b" * 4000, "pictures": paths}]
    assert messages.fitting(waiting) == waiting[:1]
    assert messages.fitting([{"text": "a" * 4000}, {"text": "b" * 4000}]) != waiting[:1]


def test_only_its_own_pictures_open_without_a_question(tmp_path: Path) -> None:
    root = tmp_path / "pictures"
    [path] = pictures.keep(root, "demo/102", "20261224T100000Z-00000001", [PNG])
    rule = f"Read(/{path.parent}/**)"
    assert pictures.allow(root, "demo/102") == ["--allowedTools", rule]
    assert rule.startswith("Read(//")  # one `/` would be a path in the project
    assert pictures.allow(root, "demo/103") != pictures.allow(root, "demo/102")
    assert pictures.allow(None, "demo/102") == []
    args = ClaudeChat(None, images=root).args("demo/102", "opus", None)
    at = args.index("--allowedTools")
    assert args[at + 1] == rule and args[at + 2].startswith("--")  # takes all up to a flag
    assert "--allowedTools" not in ClaudeChat(None).args("x", "opus", None)


def test_a_step_run_gets_the_rule_too(tmp_path: Path, monkeypatch) -> None:
    from test_runner_claude import SESSION, STEP

    launched = []

    async def launch(self: object, step: object, cwd: Path, args: list[str], *_: object) -> None:
        launched.append(args)

    monkeypatch.setattr(ClaudeCodeRunner, "_launch", launch)
    runner = ClaudeCodeRunner(["foot"], "http://hub", images=tmp_path)
    asyncio.run(runner.start(STEP, SESSION, "opus", tmp_path, "go", project="demo"))
    asyncio.run(runner.resume(STEP, SESSION, tmp_path, "go", project="demo"))
    rule = pictures.allow(tmp_path, f"demo/{STEP.step}")
    for args in launched:
        at = args.index("--allowedTools")
        assert args[at : at + 2] == rule and args[at + 2].startswith("--")
