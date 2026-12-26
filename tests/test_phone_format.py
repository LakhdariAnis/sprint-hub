"""The example files of `docs/phone-format.md`: they load, their signatures hold, and they say
what the document says. The app's tests read the same files."""

import hashlib
import hmac
import json
import re
from datetime import date, datetime
from pathlib import Path

import pytest

from hubd import permits
from hubd.screen import unseal

ROOT = Path(__file__).parent
PHONE = ROOT / "fixtures" / "phone"
DOC = (ROOT.parent / "docs" / "phone-format.md").read_text()
KEY = json.loads((PHONE / "key.json").read_text())
INBOX = sorted((PHONE / "inbox").glob("*.json"))
BAD = sorted((PHONE / "bad").glob("*.json"))
CHATS = ["chats/notes/301.json", "chats/robot-arm/12.json"]
FREE = "free-chats/7d3f1c52-0b1e-4a57-9c1d-2f6f0e6a9b10.json"
STATES = ["state.json", "state-empty.json"]

FIELDS = {
    "usage": "account five_hour week at why title color login used",
    "projects": "id name short color icon lane sprint account hours_left state mails new_chat "
    "all_sprints",
    "sprints": "project sprint parallel review total done checked branch base why_not busy bulk_no "
    "needs with_me models",
    "steps": "project step title sprint state by run started_at done_at minutes checked tasks "
    "about blocked report test account full move chat",
    "bulk": "project sprint state steps step why waiting",
    "needs": "kind project step sprint text since",
    "questions": "project step text options recommended",
    "deadlines": "date text tags link tick",
    "plan": "date started lanes goals",
    "apps": "id name",
    "chats": "chat project place folder title model effort account was full move used_at open run "
    "error file action report",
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
    # 0.10.0
    "start_step": "project step",
    "start_bulk": "project sprint steps",
    "stop_step": "project step",
    "stop_bulk": "project sprint running",
    "stop_chat": "chat",
    "new_chat": "project place model effort text pictures",
    "chat_message": "chat text pictures",
    "chat_model": "chat model effort",
    "new_project": "name kind text pictures",
    "permission": "chat request hash answer",
    # 0.11.0
    "usage_open": "",
    "screen_on": "project step show",
    "screen_off": "",
    # 1.0.0
    "move_chat": "account",
    "project_account": "project account",
}
RESOURCES = {
    "": "at pc line projects other",
    "pc": "cpu cores ram ram_total heat fan disk battery plugged",
    "line": "cpu ram heat fan",
    "projects": "project ram cpu items",
    "items": "kind id title ram cpu programs",
    "programs": "name ram cpu",
    "other": "ram cpu",
}
SCREEN = "project step app show until secret"
SECRET = "host port user password until"
PICTURE = "name size sha256"
FILE = "project step chat name size at path why"
ASK = "chat request call hash wide why laptop"
COLORS = "bg dk dkr lt sel mu fg fg2 fg3 ac r y o g c b m"
ICON = re.compile(r"[1.]{9}(\|[1.]{9}){8}")
WORDS = {
    ("projects", "color"): {"ac", "r", "y", "o", "g", "m", "b", "c"},
    ("projects", "state"): {"needs you", "running", "quiet"},
    ("sprints", "review"): {"sprint", "step"},
    ("steps", "state"): {"todo", "doing", "done", "changes"},
    ("steps", "by"): {"claude", "me"},
    ("steps", "run"): {"running", "asks", "gone", None},
    ("chats", "run"): {"running", "asks", None},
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
    assert names - old == {
        *STATES,
        "key.json",
        "ask.json",
        "ask-long.json",
        *CHATS,
        FREE,
    } | taps | {"resources.json", "files.json", "files/1f0c5a7e9b2d4c68", "files/8e41b7d2c09a35f6"}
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
    fields = {"version", "id", "made_at", "action", *ACTIONS[tap["action"]].split()}
    if tap["action"] == "screen_on" and "step" not in tap:  # from 1.0.0 on
        fields = {"version", "id", "made_at", "action", "show" if "show" in tap else "app"}
    if tap["action"] == "move_chat":
        fields |= {"chat"} if "chat" in tap else {"project", "step"}
    if tap["action"] == "message":  # the app of 0.9.0 sends none
        fields |= tap.keys() & {"pictures"}
    assert set(tap) == fields
    assert all(set(p) == set(PICTURE.split()) for p in tap.get("pictures", []))
    assert tap["version"] == 1
    assert tap["id"] == path.stem
    assert re.fullmatch(r"\d{8}T\d{6}Z-[0-9a-f]{8}", tap["id"])
    assert is_moment(tap["made_at"])
    assert path.stat().st_size <= 32 * 1024


def test_every_action_has_an_example() -> None:
    taps = [json.loads(json.loads(p.read_text())["payload"]) for p in INBOX]
    assert {t["action"] for t in taps} == set(ACTIONS)
    assert {t["goal"] is None for t in taps if t["action"] == "plan"} == {True, False}


def test_a_message_has_an_example_with_and_without_pictures() -> None:
    taps = [json.loads(json.loads(p.read_text())["payload"]) for p in INBOX]
    assert {"pictures" in t for t in taps if t["action"] == "message"} == {True, False}


def test_the_screen_has_an_example_for_a_step_an_app_and_all_of_it() -> None:
    taps = [json.loads(json.loads(p.read_text())["payload"]) for p in INBOX]
    on = [{*t} & {"step", "app", "show"} for t in taps if t["action"] == "screen_on"]
    assert on == [{"step", "show"}, {"app"}, {"show"}]


def test_a_move_has_an_example_for_a_chat_and_a_step() -> None:
    taps = [json.loads(json.loads(p.read_text())["payload"]) for p in INBOX]
    assert {"chat" in t for t in taps if t["action"] == "move_chat"} == {True, False}


def test_a_permission_question() -> None:
    """The hash is over `call` as it is; the example tap answers this question."""
    ask = load("ask.json")
    is_question(ask)
    call = json.loads(ask["call"])
    assert ask["call"] == permits.call(call["tool"], call["input"], Path(call["folder"]))
    taps = [json.loads(json.loads(p.read_text())["payload"]) for p in INBOX]
    [tap] = [t for t in taps if t["action"] == "permission"]
    assert {k: tap[k] for k in ("chat", "request", "hash")} == {
        k: ask[k] for k in ("chat", "request", "hash")
    }


def is_question(ask: dict) -> None:
    """Also for the files hubd writes."""
    assert set(ask) == set(ASK.split())
    if ask["laptop"]:  # not cut: nothing of it is there, and nothing to answer
        assert (ask["call"], ask["hash"], ask["wide"]) == (None, None, False)
        return
    assert ask["hash"] == hashlib.sha256(ask["call"].encode()).hexdigest()
    assert set(json.loads(ask["call"])) == {"tool", "input", "folder"}


def test_a_question_that_is_too_long() -> None:
    ask = load("ask-long.json")
    is_question(ask)
    assert "too long for the phone" in ask["laptop"]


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
        *("version", "written_at", "key_check", "theme", "profile", "places", "folders", "acks"),
        "resources",
        "screen",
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
    for account in state["usage"]:
        limits = [account["five_hour"], account["week"]]
        assert account["why"] or None not in limits  # no number: it says why
        assert is_moment(account["at"]) if account["at"] else limits == [None, None]
        for limit in filter(None, limits):
            assert set(limit) == {"percent", "level", "resets_at"}
            assert limit["level"] in ("ok", "warn", "full")
            assert limit["resets_at"] is None or is_moment(limit["resets_at"])
    if state["resources"]:
        are_resources(state["resources"])
    if screen := state["screen"]:
        assert set(screen) == set(SCREEN.split())
        assert screen["show"] in ("apart", "whole") and is_moment(screen["until"])
    assert len(state["plan"]) == 2
    for ack in state["acks"].values():
        assert set(ack) == {"result", "reason", "at"}
        assert ack["result"] in ("waiting", "done", "refused")
        assert ack["reason"] or ack["result"] != "refused"
        assert is_moment(ack["at"])


def are_resources(view: dict) -> None:
    """Also for the files hubd writes: `test_phone_resources.py`."""

    def has(item: dict, name: str) -> None:
        assert set(item) == set(RESOURCES[name].split()), name

    has(view, "")
    assert is_moment(view["at"])
    for name in ("pc", "line", "other"):
        has(view[name], name)
    assert len({len(points) for points in view["line"].values()}) == 1
    for project in view["projects"]:
        has(project, "projects")
        for item in project["items"]:
            has(item, "items")
            assert item["kind"] in ("step", "chat", "job") and item["title"]
            assert len(item["programs"]) <= 5
            for program in item["programs"]:
                has(program, "programs")
    for what in ("ram", "cpu"):  # the sum is the PC
        mine = sum(p[what] or 0 for p in view["projects"])
        assert mine + view["other"][what] == pytest.approx(view["pc"][what], abs=0.01)
        for p in view["projects"]:
            if p["items"]:
                assert sum(i[what] or 0 for i in p["items"]) == pytest.approx(p[what] or 0)


def test_the_live_numbers_are_newer_than_those_in_the_state() -> None:
    live, state = load("resources.json"), load("state.json")
    assert set(live) == {"version", "resources"} and live["version"] == 1
    are_resources(live["resources"])
    old, new = (datetime.fromisoformat(x["resources"]["at"]) for x in (state, live))
    assert old < new
    runs = {(s["project"], s["step"]) for s in state["steps"] if s["run"]}
    chats = {c["chat"] for c in state["chats"] if c["run"]}
    for p in state["resources"]["projects"]:
        assert (p["project"], bool(p["items"])) != ("internship", True)
        for i in p["items"]:
            assert i["id"] in chats or (p["project"], i["id"]) in runs


def test_the_password_of_the_screen() -> None:
    """The app's tests read the same one."""
    screen = load("state.json")["screen"]
    what = unseal(KEY["key"], screen["secret"])
    assert set(what) == set(SECRET.split()) and what["until"] == screen["until"]
    assert what["password"] not in (PHONE / "state.json").read_text()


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
        if test := s["test"]:
            assert s["report"] and set(test) == {"text", "opens"} and test["text"]
        if s["chat"]:
            assert s["chat"] == f"phone/chats/{s['project']}/{s['step']}.json"
    for s in state["sprints"]:
        of = (s["project"], s["sprint"])
        mine = {x["step"]: x for x in state["steps"] if (x["project"], x["sprint"]) == of}
        assert s["busy"] is None or steps[s["project"], s["busy"]]["run"]
        assert set(s["needs"]) == {k for k, x in mine.items() if x["blocked"]}
        assert set(s["with_me"]) <= set(mine)
        to_run = {
            k
            for k, x in mine.items()
            if x["by"] == "claude" and (x["state"] in ("todo", "changes") or x["run"] == "gone")
        }
        assert set(s["models"]) == to_run
        assert all(s["models"].values())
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
    assert all(re.fullmatch(r"\w[\w -]{0,29}", name) for name in state["places"])
    for c in state["chats"]:
        assert c["project"] is None or c["project"] in projects
        assert sum(c[k] is not None for k in ("project", "place", "folder")) <= 1
        assert is_moment(c["used_at"]) and c["title"]
        assert c["file"] in (None, f"phone/free-chats/{c['chat']}.json")
        if (report := c["report"]) is not None:
            assert set(report) == {"path", "at", "pictures", "videos"} and is_moment(report["at"])
            assert report["path"] == f"phone/chat-reports/{c['chat']}/report.md"
    for x in [*state["steps"], *state["chats"]]:
        assert x["account"] in ("claude", "personal", "backup")
        if x["full"]:
            assert x["full"]["account"] == x["account"]
            assert x["account"] not in x["full"]["go_on"]
        if x["move"]:
            assert set(x["move"]) == {"to", "state", "reason"}
            assert x["move"]["state"] in ("waiting", "moving", "refused")
    assert len(state["folders"]) <= 8 and all(f.startswith("~/") for f in state["folders"])
    used = [datetime.fromisoformat(c["used_at"]) for c in state["chats"]]
    assert used == sorted(used, reverse=True) and len(used) <= 20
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
        if tap["action"] in ("start_step", "stop_step"):
            step = steps[tap["project"], tap["step"]]
            assert (step["run"] is None) == (tap["action"] == "start_step")
            assert step["blocked"] is None
        if tap["action"] == "screen_on" and "step" in tap:
            assert steps[tap["project"], tap["step"]]["test"]
        if "app" in tap:
            assert tap["app"] in [a["id"] for a in state["apps"]]
        if tap["action"] in ("start_bulk", "stop_bulk"):
            of = (tap["project"], tap["sprint"])
            ticked = tap.get("steps", [])
            [sprint] = [s for s in state["sprints"] if (s["project"], s["sprint"]) == of]
            for n, s in enumerate(ticked):
                assert s not in sprint["with_me"]
                assert set(sprint["needs"].get(s, [])) <= set(ticked[:n])
            assert (sprint["bulk_no"] is None) == (tap["action"] == "start_bulk")
            assert all(steps[of[0], s]["sprint"] == of[1] for s in tap.get("steps", []))
            [run] = [b for b in state["bulk"] if (b["project"], b["sprint"]) == of]
            assert (run["state"] == "running") == (tap["action"] == "stop_bulk")
        if tap["action"] == "new_chat":
            open_ = [p["id"] for p in state["projects"] if p["new_chat"]]
            assert tap["project"] in open_ or tap["place"] in state["places"]
        if tap["action"] in ("chat_message", "stop_chat", "permission"):
            [chat] = [c for c in state["chats"] if c["chat"] == tap["chat"]]
            assert chat["run"] == ("asks" if tap["action"] == "permission" else "running")
        if tap["action"] == "move_chat":
            of = steps.get((tap.get("project"), tap.get("step"))) or next(
                c for c in state["chats"] if c["chat"] == tap.get("chat")
            )
            assert of["account"] != tap["account"]
        if tap["action"] == "chat_model":
            [chat] = [c for c in state["chats"] if c["chat"] == tap["chat"]]
            assert chat["run"] is None  # hubd refuses it while Claude answers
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
    top = {"version", "project", "step", "written_at", "readable", "why", "cut", "asks"}
    assert set(chat) == top | {"messages"}
    assert chat["asks"] == []
    assert is_moment(chat["written_at"])
    assert name == f"chats/{chat['project']}/{chat['step']}.json"
    assert bool(chat["why"]) != chat["readable"]
    assert chat["readable"] or not chat["messages"]


def test_chat() -> None:
    chat = load("chats/notes/301.json")
    assert {m["from"] for m in chat["messages"]} == {"claude", "me", "work"}
    acks = load("state.json")["acks"]
    for m in chat["messages"]:
        assert set(m) == {"from", "at", "text", "action", "pictures"}
        assert m["at"] is None or is_moment(m["at"])
        assert m["action"] is None or acks[m["action"]]["result"] == "done"


def is_free_chat(chat: dict) -> None:
    """Also for the files hubd writes: `test_phone_free_chats.py`."""
    top = {"version", "chat", "written_at", "readable", "why", "cut", "asks", "messages"}
    assert set(chat) == top
    for ask in chat["asks"]:
        is_question(ask)
    assert is_moment(chat["written_at"])
    assert bool(chat["why"]) != chat["readable"]
    for m in chat["messages"]:
        assert set(m) == {"from", "at", "text", "action", "pictures"}
        assert m["from"] in ("claude", "me", "work")


def test_a_chat_without_a_step() -> None:
    chat, state = load(FREE), load("state.json")
    is_free_chat(chat)
    [listed] = [c for c in state["chats"] if c["file"] == f"phone/{FREE}"]
    first = chat["messages"][0]
    assert (listed["chat"], listed["action"]) == (chat["chat"], first["action"])
    assert state["acks"][first["action"]]["result"] == "done"


def test_the_document_names_every_field_and_action() -> None:
    words = set(re.findall(r"[a-z_][a-z_0-9]*", " ".join(re.findall(r"`[^`\n]+`", DOC))))
    named = " ".join(
        [*FIELDS, *FIELDS.values(), *ACTIONS, *ACTIONS.values(), COLORS, "theme profile places"]
        + [PICTURE, ASK, SCREEN, SECRET, "test opens", *RESOURCES.values()]
    ).split()
    assert not {n for n in named if n not in words}


def is_files(data: dict) -> None:
    assert set(data) == {"version", "files"} and data["version"] == 1
    for f in data["files"]:
        assert set(f) == set(FILE.split())
        assert (f["step"] is None) != (f["chat"] is None) and (f["project"] or f["chat"])
        assert (f["path"] is None) != (f["why"] is None)
        assert f["path"] is None or re.fullmatch(r"phone/files/[0-9a-f]{16}", f["path"])
        assert f["size"] > 0 and is_moment(f["at"])


def test_files() -> None:
    data = load("files.json")
    is_files(data)
    ats = [datetime.fromisoformat(f["at"]) for f in data["files"]]
    assert ats == sorted(ats, reverse=True)
    for f in data["files"]:
        copy = PHONE.parent / (f["path"] or "none")
        assert not copy.is_file() or copy.stat().st_size == f["size"]
