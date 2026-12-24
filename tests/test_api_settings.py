from pathlib import Path

from fastapi.testclient import TestClient
from test_api_chats import until

from hubd.api import create_app
from hubd.daemon import Hub
from hubd.settings import load_settings

GOOD = {"terminal": ["foot", "--working-directory={cwd}"], "reminder_hour": 8}


def toml(hub: Hub) -> Path:
    return hub.vault / "hub.toml"


def test_get_defaults(hub: Hub) -> None:
    body = TestClient(create_app(hub)).get("/settings").json()
    assert body == {
        "path": str(toml(hub)),
        "terminal": ["xdg-terminal-exec", "--dir={cwd}"],
        "reminder_hour": 9,
        "notify_waiting": True,
        "phone": False,
        "runs_ram_gb": 9,
        "laptop_ram_gb": 4.5,
        "free_ram_gb": 2,
        "free_disk_gb": 10,
        "places": {"personal": "~/Projects/personal", "benwhispers": "~/Work/benwhispers"},
        "error": None,
        "comments": False,
        "restart": [],
    }


def test_put_saves_and_applies(hub: Hub) -> None:
    toml(hub).write_text("# mine\nreminder_hour = 7\n")
    client = TestClient(create_app(hub, reminder_hour=7))
    assert client.get("/settings").json()["comments"] is True
    response = client.put("/settings", json=GOOD)
    assert response.status_code == 200
    assert response.json()["reminder_hour"] == 8
    assert load_settings(toml(hub)).terminal == GOOD["terminal"]
    assert client.get("/settings").json()["terminal"] == GOOD["terminal"]
    assert client.get("/settings").json()["comments"] is False


def test_bad_values_are_refused_and_the_file_stays(hub: Hub) -> None:
    toml(hub).write_text("reminder_hour = 7\n")
    client = TestClient(create_app(hub))
    for bad, text in (
        ({**GOOD, "reminder_hour": 99}, "reminder_hour: must be 0–23"),
        ({**GOOD, "terminal": ["foot"]}, "terminal: must contain {cwd}"),
        ({**GOOD, "terminal": "foot {cwd}"}, "terminal: "),
        ({**GOOD, "reminder_hour": "late"}, "reminder_hour: "),
        ({**GOOD, "runs_ram_gb": 1}, "runs_ram_gb: must be 1.5–1000 GB"),
        ({**GOOD, "laptop_ram_gb": 1}, "laptop_ram_gb: must be 1.5–1000 GB"),
        ({**GOOD, "free_ram_gb": -1}, "free_ram_gb: must be 0–1000 GB"),
        ({**GOOD, "free_ram_gb": ""}, "free_ram_gb: "),
        ({**GOOD, "free_disk_gb": -1}, "free_disk_gb: must be 0–1000 GB"),
        ({**GOOD, "places": {"../x": "~/x"}}, "places: a name is 1–30 letters"),
        ({**GOOD, "places": {"x": "x"}}, "places: the folder of x must start with / or ~/"),
    ):
        response = client.put("/settings", json=bad)
        assert response.status_code == 422
        assert text in response.json()["detail"]
    assert toml(hub).read_text() == "reminder_hour = 7\n"
    assert client.get("/settings").json()["reminder_hour"] == 7


def test_broken_file_shows_defaults_and_the_error_then_a_save_heals_it(hub: Hub) -> None:
    toml(hub).write_text("broken = [\n")
    client = TestClient(create_app(hub))
    body = client.get("/settings").json()
    assert body["terminal"] == ["xdg-terminal-exec", "--dir={cwd}"]
    assert body["error"].startswith(str(toml(hub)))
    assert client.put("/settings", json=GOOD).json()["error"] is None
    assert load_settings(toml(hub)).reminder_hour == 8


def test_put_reaches_the_runner(hub: Hub) -> None:
    hub.runner.terminal = ["old", "{cwd}"]
    app = create_app(hub)
    TestClient(app).put("/settings", json=GOOD)
    assert hub.runner.terminal == GOOD["terminal"]


def test_notify_waiting_off_sends_nothing(hub: Hub, notifier) -> None:
    client = TestClient(create_app(hub))
    off = client.put("/settings", json={**GOOD, "notify_waiting": False})
    assert off.json()["notify_waiting"] is False
    assert load_settings(toml(hub)).notify_waiting is False
    body = {"session_id": "3f2a…c91", "step": "102", "kind": "turn"}
    assert client.post("/runs/waiting", json=body).json() == {"sent": False}
    assert notifier.sent == []
    client.put("/settings", json={**GOOD, "notify_waiting": True})
    assert client.post("/runs/waiting", json=body).json() == {"sent": True}


def test_notify_waiting_off_also_silences_chats(hub: Hub, notifier) -> None:
    client = TestClient(create_app(hub))
    client.put("/settings", json={**GOOD, "notify_waiting": False})
    with client:
        chat_id = client.post("/chats", json={"model": "haiku", "effort": "low"}).json()["id"]
        client.post(f"/chats/{chat_id}/message", json={"text": "say hi"})
        until(lambda: not client.get(f"/chats/{chat_id}").json()["busy"])
        assert notifier.sent == []
        client.put("/settings", json={**GOOD, "notify_waiting": True})
        client.post(f"/chats/{chat_id}/message", json={"text": "again"})
        until(lambda: notifier.sent)
    assert notifier.sent == [("Claude answered", "say hi")]


def test_a_projects_colour_and_short_name_save_and_clear(hub: Hub) -> None:
    client = TestClient(create_app(hub))
    file = hub.vault / "projects" / "demo" / "project.md"
    before = file.read_text()

    def demo() -> dict:
        return next(p for p in client.get("/projects").json() if p["id"] == "demo")

    default = (demo()["color"], demo()["short"])
    response = client.patch("/projects/demo", json={"color": "r", "short": "no"})
    assert (response.json()["color"], response.json()["short"]) == ("r", "no")
    assert (demo()["color"], demo()["short"], demo()["short_set"]) == ("r", "no", "no")
    for bad in ({"color": "pink"}, {"short": "abc"}, {"short": "4"}):
        assert client.patch("/projects/demo", json=bad).status_code == 422
    client.patch("/projects/demo", json={"color": None, "short": None})
    assert (demo()["color"], demo()["short"]) == default
    assert file.read_text() == before


def test_a_save_keeps_what_the_page_does_not_send(hub: Hub) -> None:
    toml(hub).write_text("phone = true\nruns_ram_gb = 12\nfree_disk_gb = 20\n")
    client = TestClient(create_app(hub))
    assert client.put("/settings", json=GOOD).json()["phone"] is True
    saved = load_settings(toml(hub))
    assert (saved.phone, saved.runs_ram_gb, saved.free_ram_gb) == (True, 12, 2)
    assert saved.free_disk_gb == 20


def test_the_places_stay_with_a_save(hub: Hub) -> None:
    toml(hub).write_text('[places]\n"my \\"notes\\"" = "~/n"\n')
    client = TestClient(create_app(hub))
    assert "places: a name" in client.get("/settings").json()["error"]
    places = {"notes": '/a "b"/ü', "Été 2": "~/e"}
    toml(hub).write_text("[places]\nnotes = '/a \"b\"/ü'\n\"Été 2\" = '~/e'\n")
    client = TestClient(create_app(hub))
    assert client.put("/settings", json=GOOD).json()["places"] == places
    assert load_settings(toml(hub)).places == places
    client.put("/settings", json={"places": {}})
    assert load_settings(toml(hub)).places == {}



def test_the_room_for_runs_saves_as_the_page_sends_it(hub: Hub) -> None:
    client = TestClient(create_app(hub))
    answer = client.put("/settings", json={"runs_ram_gb": "4.5", "free_ram_gb": "0"}).json()
    assert (answer["runs_ram_gb"], answer["free_ram_gb"]) == (4.5, 0)
    assert load_settings(toml(hub)).runs_ram_gb == 4.5
