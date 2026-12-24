from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from hubd import api
from hubd.daemon import Hub


def test_root_serves_built_index(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "index.html").write_text("<div id=app></div>")
    monkeypatch.setattr(api, "WEB_DIST", tmp_path)
    client = TestClient(api.create_app())
    assert client.get("/").text == "<div id=app></div>"
    assert client.get("/health").json()["ok"] is True


def test_root_says_how_to_build(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api, "WEB_DIST", tmp_path / "missing")
    response = TestClient(api.create_app()).get("/")
    assert response.status_code == 200
    assert "npm run build" in response.text


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({"Host": "127.0.0.1:8765"}, 200),
        ({"Host": "127.0.0.1:8765", "Origin": "http://127.0.0.1:8765"}, 200),
        ({"Host": "127.0.0.1:8765", "Origin": "http://localhost:5173"}, 200),  # `npm run dev`
        ({"Host": "127.0.0.1:8765", "Origin": "https://evil.example"}, 403),
        ({"Host": "127.0.0.1:8765", "Origin": "http://127.0.0.1.evil.example"}, 403),
        ({"Host": "127.0.0.1:8765", "Origin": "null"}, 403),
        ({"Host": "127.0.0.1:8765", "Origin": "http://[broken"}, 403),
        ({"Host": "evil.example:8765"}, 403),  # its name leads to 127.0.0.1
    ],
)
def test_only_a_page_of_this_pc_may_ask(headers: dict[str, str], status: int) -> None:
    assert TestClient(api.create_app()).get("/health", headers=headers).status_code == status


def test_a_foreign_page_starts_nothing(hub: Hub) -> None:
    client, path = TestClient(api.create_app(hub)), "/steps/demo/104/start"
    assert client.post(path, headers={"Origin": "https://evil.example"}).status_code == 403
    assert hub.entry("demo", "104").step.state == "changes"
    assert client.post(path, headers={"Origin": "http://127.0.0.1:8765"}).status_code == 200
