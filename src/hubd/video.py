"""Make a report's video smaller with ffmpeg, the one place hubd runs it. Optional: no ffmpeg, no
change."""

import asyncio
import re
import shutil
from contextlib import suppress
from pathlib import Path

LIMIT = 5_000_000  # bytes a report's video may have
TIMEOUT = 600  # seconds one ffmpeg call gets
AUDIO = 64_000  # bits per second
# At most 720p, the short side: a phone's video stands upright. H.264 needs even sizes.
SCALE = "scale='if(gt(iw,ih),-2,trunc(min(720,iw)/2)*2)':'if(gt(iw,ih),trunc(min(720,ih)/2)*2,-2)'"
_DURATION = re.compile(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)")


class Failed(Exception):
    """Why the video stays as it is."""


async def shrink(video: Path, out: Path, limit: int = LIMIT) -> None:
    """Write a copy of `video` under `limit` bytes to `out` (H.264 mp4); `Failed` with the reason.

    Cancelled (hubd stops): ffmpeg is killed.
    """
    exe = shutil.which("ffmpeg")
    if exe is None:
        raise Failed("ffmpeg not on PATH")
    _, about = await _run(exe, "-i", str(video))  # no output file: it only tells what it read
    rate: list[str] = []
    if m := _DURATION.search(about):  # a stream recording may have none: quality alone decides
        seconds = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])
        # The buffer lets one second more through; 5% is left for the container.
        bits = max(int(limit * 8 * 0.95 / (seconds + 1)) - AUDIO, 50_000)
        rate = ["-maxrate", str(bits), "-bufsize", str(bits)]
    code, said = await _run(
        exe, "-y", "-i", str(video), "-vf", SCALE, "-c:v", "libx264", "-crf", "26", *rate,
        "-pix_fmt", "yuv420p", "-threads", "2", "-c:a", "aac", "-b:a", str(AUDIO),
        "-movflags", "+faststart", str(out),
    )  # fmt: skip
    if code != 0 or not out.is_file():
        lines = said.strip().splitlines()
        raise Failed(f"ffmpeg failed: {lines[-1] if lines else f'exit {code}'}")
    if (size := out.stat().st_size) > limit:
        raise Failed(f"still {size / 1e6:.1f} MB after ffmpeg")


async def _run(exe: str, *args: str) -> tuple[int | None, str]:
    """The exit code and stderr of one ffmpeg call."""
    try:
        process = await asyncio.create_subprocess_exec(
            exe, "-nostdin", "-hide_banner", *args,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )  # fmt: skip
    except OSError as exc:
        raise Failed(f"ffmpeg does not run: {exc}") from exc
    try:
        async with asyncio.timeout(TIMEOUT):
            _, err = await process.communicate()
    except TimeoutError:
        raise Failed(f"ffmpeg took over {TIMEOUT // 60} min") from None
    finally:
        if process.returncode is None:
            with suppress(ProcessLookupError):
                process.kill()
            await process.wait()
    return process.returncode, err.decode(errors="replace")
