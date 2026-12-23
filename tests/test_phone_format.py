"""The example files of `docs/phone-format.md`: they load, their signatures hold, and they say
what the document says. The app's tests read the same files."""

import hashlib
import hmac
import json
import re
from datetime import date, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).parent
PHONE = ROOT / "fixtures" / "phone"
DOC = (ROOT.parent / "docs" / "phone-format.md").read_text()
KEY = json.loads((PHONE / "key.json").read_text())
INBOX = sorted((PHONE / "inbox").glob("*.json"))
BAD = sorted((PHONE / "bad").glob("*.json"))
CHATS = ["chats/notes/301.json", "chats/robot-arm/12.json"]
STATES = ["state.json", "state-empty.json"]

FIELDS = {
    "projects": "id name short color icon lane sprint hours_left state mails",
    "sprints": "project sprint parallel review total done checked branch base why_not",
    "steps": "project step title sprint state by run started_at done_at minutes checked tasks "
    "about blocked report chat",
    "bulk": "project sprint state steps step why waiting",
    "needs": "kind project step sprint text since",
    "questions": "project step text options recommended",
    "deadlines": "date text tags link tick",
    "plan": "date started lanes goals",
}
ACTIONS = {
    "checked": "project step done_at",
    "checked_steps": "project steps",
    "changes": "project step done_at comment",
    "approve_step": "project step done_at",
    "approve_sprint": "project sprint steps",
    "answer": "project step question answer",
    "deadline": "date text",
    "plan": "date project mode goal",
    "message": "project step text",
    "profile": "choice",
}
COLORS = "bg dk dkr lt sel mu fg fg2 fg3 ac r y o g c b m"
ICON = re.compile(r"[1.]{9}(\|[1.]{9}){8}")
WORDS = {
    ("projects", "color"): {"ac", "r", "y", "o", "g", "m", "b", "c"},
    ("projects", "state"): {"needs you", "running", "quiet"},
    ("sprints", "review"): {"sprint", "step"},
    ("steps", "state"): {"todo", "doing", "done", "changes"},
    ("steps", "by"): {"claude", "me"},
    ("steps", "run"): {"running", "asks", "gone", None},
    ("bulk", "state"): {"running", "done", "stopped"},
    ("needs", "kind"): {
        "check",
        "question",
        "permission",
        "account",
        "stopped",
        "needs you",
        "mail",
    },
}


def load(name: str) -> dict:
    return json.loads((PHONE / name).read_text())


def mac(data: bytes) -> str:
    return hmac.new(KEY["key"].encode("ascii"), data, hashlib.sha256).hexdigest()


def is_moment(text: str) -> bool:
    return datetime.fromisoformat(text).tzinfo is not None


def test_every_example_file_is_known() -> None:
    names = {str(p.relative_to(PHONE)) for p in PHONE.rglob("*") if p.is_file()}
    names = {n for n in names if not n.startswith("reports/demo/")}  # the app's demo report
    taps = {str(p.relative_to(PHONE)) for p in INBOX + BAD}
    old = {n for n in names if n.startswith("reports/") and n.endswith(".json")}
    assert old == {"reports/robot-arm.json"}
    assert names - old == {*STATES, "key.json", *CHATS} | taps
    assert len(BAD) == 1


def test_key() -> None:
    typed = re.sub(r"[ -]", "", KEY["typed"]).upper().translate(str.maketrans("OIL", "011"))
    assert typed == KEY["code"].replace("-", "") == KEY["key"]
    assert re.fullmatch(r"[0-9A-HJKMNP-TV-Z]{20}", KEY["key"])
    assert KEY["key_check"] == mac(b"key")[:8] == load("state.json")["key_check"]


@pytest.mark.parametrize("path", INBOX, ids=lambda p: p.stem)
def test_tap(path: Path) -> None:
    file = json.loads(path.read_text())
    assert set(file) == {"payload", "sig"}
    assert file["sig"] == mac(file["payload"].encode())
    tap = json.loads(file["payload"])
    assert set(tap) == {"version", "id", "made_at", "action", *ACTIONS[tap["action"]].split()}
    assert tap["version"] == 1
    assert tap["id"] == path.stem
    assert re.fullmatch(r"\d{8}T\d{6}Z-[0-9a-f]{8}", tap["id"])
    assert is_moment(tap["made_at"])
    assert path.stat().st_size <= 32 * 1024


def test_every_action_has_an_example() -> None:
    taps = [json.loads(json.loads(p.read_text())["payload"]) for p in INBOX]
    assert {t["action"] for t in taps} == set(ACTIONS)
    assert {t["goal"] is None for t in taps if t["action"] == "plan"} == {True, False}


def test_examples_need_the_exact_bytes() -> None:
    """Reading and writing a payload again changes it: `\\/`, as Android does."""
    payloads = [json.loads(p.read_text())["payload"] for p in INBOX]
    assert any("\\/" in p for p in payloads)
    assert any(not p.isascii() for p in payloads)


def test_bad_signature() -> None:
    file = json.loads(BAD[0].read_text())
    assert set(file) == {"payload", "sig"}
    assert re.fullmatch(r"[0-9a-f]{64}", file["sig"])
    assert file["sig"] != mac(file["payload"].encode())
    assert json.loads(file["payload"])["action"] == "message"  # only the signature is wrong


@pytest.mark.parametrize("name", STATES)
def test_state_has_every_field(name: str) -> None:
    has_every_field(load(name))


def has_every_field(state: dict) -> None:
    """Also for the file hubd writes: `test_phone.py`."""
    assert set(state) == {
        *("version", "written_at", "key_check", "theme", "profile", "acks"),
        *FIELDS,
    }
    assert state["version"] == 1
    assert is_moment(state["written_at"])
    for part, fields in FIELDS.items():
        for item in state[part]:
            assert set(item) == set(fields.split()), part
    for (part, field), words in WORDS.items():
        assert {item[field] for item in state[part]} <= words, field
    if theme := state["theme"]:
        assert set(theme) == {"mode", "colors"}
        assert theme["mode"] in ("dark", "light")
        assert set(theme["colors"]) == set(COLORS.split())
        assert all(re.fullmatch(r"#[0-9a-fA-F]{6}", c) for c in theme["colors"].values())
    assert set(state["profile"]) == {"choice", "now"}
    assert state["profile"]["choice"] in ("auto", "away", "laptop")
    assert state["profile"]["now"] in ("away", "laptop")
    assert len(state["plan"]) == 2
    for ack in state["acks"].values():
        assert set(ack) == {"result", "reason", "at"}
        assert ack["result"] in ("waiting", "done", "refused")
        assert ack["reason"] or ack["result"] != "refused"
        assert is_moment(ack["at"])


def test_state_fits_together() -> None:
    fits_together(load("state.json"))


def test_the_example_shows_theme_icons_and_about() -> None:
    state = load("state.json")
    assert state["theme"]
    assert load("state-empty.json")["theme"] is None
    assert all(ICON.fullmatch(p["icon"]) for p in state["projects"])
    abouts = [s["about"] for s in state["steps"] if s["state"] == "todo"]
    assert None in abouts and any(a and a["goal"] is None for a in abouts)  # the app needs both


def fits_together(state: dict) -> None:
    projects = {p["id"] for p in state["projects"]}
    steps = {(s["project"], s["step"]): s for s in state["steps"]}
    sprints = {(s["project"], s["sprint"]) for s in state["sprints"]}
    assert len({p["short"] for p in state["projects"]}) == len(projects)
    for s in state["steps"]:
        assert s["project"] in projects
        assert (s["project"], s["sprint"]) in sprints
        assert bool(s["started_at"]) == (s["run"] is not None)
        assert all(is_moment(s[k]) for k in ("started_at", "done_at") if s[k])
        assert all(set(t) == {"text", "state"} for t in s["tasks"])
        if about := s["about"]:
            assert s["state"] == "todo"
            assert set(about) == {"goal", "tasks"}
            assert about["goal"] or about["tasks"]
            assert len(about["goal"] or "") + sum(map(len, about["tasks"])) <= 600
        if s["report"]:
            assert set(s["report"]) == {"path", "pictures", "videos"}
            assert s["report"]["path"] == f"projects/{s['project']}/reports/{s['step']}/report.md"
        if s["chat"]:
            assert s["chat"] == f"phone/chats/{s['project']}/{s['step']}.json"
    for run in state["bulk"]:
        assert (run["project"], run["sprint"]) in sprints
        assert run["steps"] and all((run["project"], s) in steps for s in run["steps"])
        assert run["step"] is None or run["step"] in run["steps"]
        assert bool(run["why"]) == (run["state"] == "stopped")
        if waiting := run["waiting"]:
            assert set(waiting) == {"step", "reason", "since"}
            assert run["state"] == "running" and waiting["step"] in run["steps"]
            assert waiting["reason"] and is_moment(waiting["since"])
    for need in state["needs"]:
        assert is_moment(need["since"])
        assert need["step"] is None or (need["project"], need["step"]) in steps
    assert [n["since"] for n in state["needs"]] == sorted(n["since"] for n in state["needs"])
    for q in state["questions"]:
        assert (q["project"], q["step"]) in steps
        assert q["recommended"] is None or q["recommended"] in q["options"]
    for d in state["deadlines"]:
        assert date.fromisoformat(d["date"])
    for day in state["plan"]:
        assert date.fromisoformat(day["date"])
        for lane in day["lanes"]:
            assert set(lane) == {"project", "mode", "goal", "title"}
            assert lane["mode"] in ("with-me", "alone")
        assert all((p, g) in steps for p, goals in day["goals"].items() for g in goals)


def test_taps_match_the_state() -> None:
    """Every example tap is one hubd would do with the example state in front of it."""
    state = load("state.json")
    steps = {(s["project"], s["step"]): s for s in state["steps"]}
    for path in INBOX:
        tap = json.loads(json.loads(path.read_text())["payload"])
        if "done_at" in tap:
            step = steps[tap["project"], tap["step"]]
            assert step["state"] == "done"
            assert step["done_at"] == tap["done_at"]
        if tap["action"] == "checked_steps":
            assert tap["steps"]
            for step_id, done_at in tap["steps"].items():
                step = steps[tap["project"], step_id]
                assert (step["state"], step["done_at"]) == ("done", done_at)
        if tap["action"] == "approve_sprint":
            of = (tap["project"], tap["sprint"])
            sprint = next(s for s in state["sprints"] if (s["project"], s["sprint"]) == of)
            assert sprint["why_not"] is None
            seen = {k[1]: s["done_at"] for k, s in steps.items() if (k[0], s["sprint"]) == of}
            assert tap["steps"] == seen
        if tap["action"] == "answer":
            assert tap["question"] in [q["text"] for q in state["questions"]]
        if tap["action"] == "deadline":
            due = {(d["date"], d["text"]) for d in state["deadlines"] if d["tick"]}
            assert (tap["date"], tap["text"]) in due
        if tap["action"] == "plan":
            day = next(d for d in state["plan"] if d["date"] == tap["date"])
            if tap["goal"] is None:
                assert tap["project"] in [x["project"] for x in day["lanes"]]
            else:
                assert tap["goal"] in day["goals"][tap["project"]]


def is_old_reports(file: dict) -> None:
    """Also for the files hubd writes: `test_phone.py`."""
    assert set(file) == {"version", "project", "reports"}
    assert file["version"] == 1 and file["reports"]
    for r in file["reports"]:
        assert set(r) == {"step", "title", "sprint", "done_at", "path", "pictures", "videos"}
        assert r["path"] == f"projects/{file['project']}/reports/{r['step']}/report.md"
    dated = [r["done_at"] is not None for r in file["reports"]]
    assert dated == sorted(dated, reverse=True)
    moments = [datetime.fromisoformat(r["done_at"]) for r in file["reports"] if r["done_at"]]
    assert moments == sorted(moments, reverse=True)


def test_old_reports() -> None:
    file = load("reports/robot-arm.json")
    is_old_reports(file)
    steps = {(s["project"], s["step"]) for s in load("state.json")["steps"]}
    assert not {("robot-arm", r["step"]) for r in file["reports"]} & steps


@pytest.mark.parametrize("name", CHATS)
def test_chat_has_every_field(name: str) -> None:
    chat = load(name)
    top = {"version", "project", "step", "written_at", "readable", "why", "cut", "messages"}
    assert set(chat) == top
    assert is_moment(chat["written_at"])
    assert name == f"chats/{chat['project']}/{chat['step']}.json"
    assert bool(chat["why"]) != chat["readable"]
    assert chat["readable"] or not chat["messages"]


def test_chat() -> None:
    chat = load("chats/notes/301.json")
    assert {m["from"] for m in chat["messages"]} == {"claude", "me", "work"}
    acks = load("state.json")["acks"]
    for m in chat["messages"]:
        assert set(m) == {"from", "at", "text", "action"}
        assert m["at"] is None or is_moment(m["at"])
        assert m["action"] is None or acks[m["action"]]["result"] == "done"


def test_the_document_names_every_field_and_action() -> None:
    words = set(re.findall(r"[a-z_][a-z_0-9]*", " ".join(re.findall(r"`[^`\n]+`", DOC))))
    named = " ".join(
        [*FIELDS, *FIELDS.values(), *ACTIONS, *ACTIONS.values(), COLORS, "theme profile"]
    ).split()
    assert not {n for n in named if n not in words}
