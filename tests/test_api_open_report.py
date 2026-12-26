from pathlib import Path

from fastapi.testclient import TestClient

from hubd.api import create_app
from hubd.daemon import Hub
from hubd.runners.base import Unavailable


def a_report(hub: Hub, text: str = "# 01\n\nDone.\n") -> str:
    entry = next(e for e in hub.index.steps if e.project == "demo")
    where = hub.vault / "projects" / "demo" / "reports" / entry.step.step
    where.mkdir(parents=True)
    (where / "report.md").write_text(text)
    return entry.step.step


def test_open_shows_the_report_hubd_lists(hub: Hub) -> None:
    step = a_report(hub)
    shown: list[tuple[str, Path, str]] = []
    client = TestClient(create_app(hub, show_report=lambda *a: shown.append(a)))
    assert client.post(f"/steps/demo/{step}/report/open").status_code == 204
    where = hub.vault / "projects" / "demo" / "reports" / step
    assert shown == [("# 01\n\nDone.\n", where, f"demo {step} · report")]


def test_open_only_a_listed_report(hub: Hub) -> None:
    shown: list = []
    client = TestClient(create_app(hub, show_report=lambda *a: shown.append(a)))
    for path in ("demo/nope", "nope/01", "demo/..%2F..%2Fetc"):
        assert client.post(f"/steps/{path}/report/open").status_code in (404, 405)
    assert shown == []


def test_open_says_why_it_cannot(hub: Hub) -> None:
    step = a_report(hub)

    def refuse(*_) -> None:
        raise Unavailable("no default browser found")

    response = TestClient(create_app(hub, show_report=refuse)).post(
        f"/steps/demo/{step}/report/open"
    )
    assert (response.status_code, response.json()["detail"]) == (503, "no default browser found")


def test_the_demo_stand_in_opens_nothing(hub: Hub) -> None:
    step = a_report(hub)
    client = TestClient(create_app(hub, demo=True))
    assert client.post(f"/steps/demo/{step}/report/open").status_code == 204
    assert client.get("/demo/opened").json() == [f"demo {step} · report"]
