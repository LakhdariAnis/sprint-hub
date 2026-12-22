"""1105: a report's video over the limit is made smaller after the run, or left alone."""

import asyncio
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest
from conftest import Recorder

from hubd import step_report, video
from hubd.daemon import Hub
from hubd.runners import fake

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="no ffmpeg")


def record(path: Path) -> None:
    """Two seconds of noise: it barely compresses, so the file is big."""
    noise = "nullsrc=s=640x360:r=10:d=2,geq=random(1)*255:128:128"
    argv = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", noise]
    subprocess.run([*argv, "-c:v", "libvpx", "-b:v", "20M", str(path)], check=True)


def about(path: Path) -> str:
    argv = ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,width,height"]
    out = subprocess.run([*argv, "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    return out.stdout


@pytest.fixture
def media(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The files FakeRunner puts next to its report; a test adds its own `demo.webm`."""
    folder = tmp_path / "media"
    shutil.copytree(fake.MEDIA, folder)
    monkeypatch.setattr(fake, "MEDIA", folder)
    monkeypatch.setattr(video, "LIMIT", 200_000)
    return folder


def run(hub: Hub) -> tuple[Path, float]:
    """The report folder after 104 ran and its videos were handled, and how long the end took."""

    async def main() -> float:
        await hub.start("demo", "104")
        at = time.monotonic()
        await asyncio.gather(*hub.runner.tasks.values())
        took = time.monotonic() - at
        assert hub.entry("demo", "104").step.state == "done"
        await asyncio.gather(*hub.shrinks)
        return took

    took = asyncio.run(main())
    return step_report.folder(hub.vault, "demo", "104"), took


@needs_ffmpeg
def test_a_big_webm_becomes_a_small_mp4_the_report_points_to(
    hub: Hub, media: Path, notifier: Recorder
) -> None:
    record(media / "demo.webm")
    assert (media / "demo.webm").stat().st_size > video.LIMIT
    folder, _ = run(hub)
    assert sorted(p.name for p in folder.iterdir()) == ["1.png", "demo.mp4", "report.md"]
    assert (folder / "demo.mp4").stat().st_size <= video.LIMIT
    assert about(folder / "demo.mp4") == "h264,640,360\n"
    text = (folder / "report.md").read_text()
    assert "](demo.mp4)" in text and "webm" not in text
    assert not any("ideo" in title for title, _ in notifier.sent)


@needs_ffmpeg
@pytest.mark.parametrize(
    ("size", "want"), [("1920x1080", "1280,720"), ("1080x1920", "720,1280"), ("321x201", "320,200")]
)
def test_at_most_720p_and_sound_stays(tmp_path: Path, size: str, want: str) -> None:
    clip = tmp_path / "in.webm"  # VP8 takes odd sizes, H.264 does not
    picture = ["-f", "lavfi", "-i", f"color=s={size}:r=5:d=0.6", "-f", "lavfi", "-i", "sine=d=0.6"]
    subprocess.run(["ffmpeg", "-v", "error", *picture, "-c:v", "libvpx", str(clip)], check=True)
    asyncio.run(video.shrink(clip, tmp_path / "out.mp4"))
    picture, sound = about(tmp_path / "out.mp4").split()
    assert picture == f"h264,{want}" and sound.startswith("aac")


@needs_ffmpeg
def test_small_videos_are_left_alone(hub: Hub, media: Path) -> None:
    folder, _ = run(hub)
    assert (folder / "demo.webm").read_bytes() == (media / "demo.webm").read_bytes()


@pytest.mark.parametrize("how", ["missing", "broken", "too big"])
def test_a_failure_keeps_the_file_and_warns(
    hub: Hub, media: Path, notifier: Recorder, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    how: str,
) -> None:  # fmt: skip
    (media / "demo.webm").write_bytes(b"x" * 300_000)
    script = tmp_path / "ffmpeg"
    script.write_text(
        "#!/bin/sh\necho bad file >&2\nexit 1\n"
        if how == "broken"
        else '#!/bin/sh\nfor last; do :; done\nhead -c 250000 /dev/zero > "$last"\n'
        if how == "too big"
        else ""
    )
    script.chmod(0o755)
    monkeypatch.setattr(video.shutil, "which", lambda _: None if how == "missing" else str(script))
    if how == "too big":  # the first call names no output: its last argument would be the video
        real = video._run

        async def only_encode(exe: str, *args: str) -> tuple[int | None, str]:
            return await real(exe, *args) if "-y" in args else (1, "")

        monkeypatch.setattr(video, "_run", only_encode)
    folder, _ = run(hub)
    assert (folder / "demo.webm").read_bytes() == b"x" * 300_000
    assert "](demo.webm)" in (folder / "report.md").read_text()
    assert sorted(p.name for p in folder.iterdir()) == ["1.png", "demo.webm", "report.md"]
    why = {"missing": "not on PATH", "broken": "bad file", "too big": "still 0.2 MB"}[how]
    [body] = [b for title, b in notifier.sent if title == "Video not made smaller"]
    assert body.startswith("demo 104 demo.webm: ") and why in body


def test_the_run_end_does_not_wait_and_a_stop_kills_ffmpeg(
    hub: Hub, media: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (media / "demo.webm").write_bytes(b"x" * 300_000)
    script, pid = tmp_path / "ffmpeg", tmp_path / "pid"
    script.write_text(f"#!/bin/sh\necho $$ > {pid}\nexec sleep 30\n")
    script.chmod(0o755)
    monkeypatch.setattr(video.shutil, "which", lambda _: str(script))

    async def main() -> None:
        await hub.start("demo", "104")
        await asyncio.wait_for(asyncio.gather(*hub.runner.tasks.values()), 10)
        assert hub.entry("demo", "104").step.state == "done" and len(hub.shrinks) == 1
        while not (pid.is_file() and pid.read_text().strip()):
            await asyncio.sleep(0.02)
        await asyncio.wait_for(hub.close(), 5)

    asyncio.run(main())
    with pytest.raises(ProcessLookupError):
        os.kill(int(pid.read_text()), 0)
    folder = step_report.folder(hub.vault, "demo", "104")
    assert (folder / "demo.webm").stat().st_size == 300_000


def test_swap_takes_a_free_name_and_every_link(tmp_path: Path) -> None:
    clip, small = tmp_path / "my demo.webm", tmp_path / "s"
    clip.write_bytes(b"big")
    (tmp_path / "my demo.mp4").write_bytes(b"another one")
    small.write_bytes(b"small")
    (tmp_path / "report.md").write_text("![a](my%20demo.webm) ![b](<my demo.webm>) x-my demo.webm")
    assert step_report.swap(clip, small, clip.stat())
    assert not clip.exists() and (tmp_path / "my demo-1.mp4").read_bytes() == b"small"
    assert (tmp_path / "my demo.mp4").read_bytes() == b"another one"
    text = (tmp_path / "report.md").read_text()
    assert text == "![a](my%20demo-1.mp4) ![b](<my demo-1.mp4>) x-my demo.webm"


def test_swap_leaves_a_video_written_again(tmp_path: Path) -> None:
    clip, small = tmp_path / "demo.mp4", tmp_path / "s"
    clip.write_bytes(b"first")
    small.write_bytes(b"small")
    was = clip.stat()
    clip.write_bytes(b"second run")
    assert not step_report.swap(clip, small, was)
    assert clip.read_bytes() == b"second run"
    clip.unlink()  # a sprint close moved it
    assert not step_report.swap(clip, small, was) and not clip.exists()
