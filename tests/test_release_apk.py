import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "release-apk.sh"

pytestmark = pytest.mark.skipif(shutil.which("keytool") is None, reason="needs a JDK")


def run(keys: Path) -> subprocess.CompletedProcess[str]:
    env = os.environ | {"SPRINT_HUB_KEYS": str(keys), "GRADLEW": "true"}  # no real build
    return subprocess.run([SCRIPT], env=env, capture_output=True, text=True)


def test_key_is_private_and_made_once(tmp_path: Path) -> None:
    keys = tmp_path / "keys"
    assert run(keys).returncode == 0
    first = (keys / "apk.p12").read_bytes()
    for name in ("apk.p12", "apk.pass"):
        assert (keys / name).stat().st_mode & 0o077 == 0
    assert run(keys).returncode == 0
    assert (keys / "apk.p12").read_bytes() == first


def test_half_a_key_is_not_replaced(tmp_path: Path) -> None:
    (tmp_path / "apk.p12").write_bytes(b"old")
    done = run(tmp_path)
    assert done.returncode == 1 and "restore" in done.stderr
    assert (tmp_path / "apk.p12").read_bytes() == b"old"
    assert not (tmp_path / "apk.pass").exists()
