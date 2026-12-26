"""The tap `move_chat` (1706), and taps that come late with the id a chat had before."""

import json

import pytest
from test_api_chats import until
from test_phone import written
from test_phone_chat_taps import DONE, App
from test_phone_chat_taps import app as app  # the fixture
from test_phone_format import fits_together, has_every_field
from test_phone_free_chats import listed

from hubd.phone_inbox import Refused, parse

SESSION = "7b1e…a04"  # of step 103
NOBODY = "there is no account nobody in hub.toml: pick another one, or add it again"


def moves(app: App):
    return app.client.app.state.moves  # type: ignore[attr-defined]


def test_a_chat_goes_on_with_its_row_file_and_taps(app: App) -> None:
    chat = app.new("the word is kiwi", place="personal")
    old = chat.id
    until(lambda: not chat.busy)
    until(lambda: listed(app, old) and listed(app, old)["file"])
    opened = listed(app, old)["action"]
    assert (listed(app, old)["account"], listed(app, old)["was"]) == ("claude", [])

    tap = app.put("move_chat", chat=old, account="personal")
    until(lambda: written(app.hub)["acks"].get(tap, {}).get("result") == "done")
    assert chat.id != old and chat.account == "personal"
    until(lambda: listed(app, chat.id) and listed(app, chat.id)["file"])
    row = listed(app, chat.id)
    assert (row["account"], row["was"], row["action"], row["move"]) == (
        "personal", [old], opened, None,
    )  # fmt: skip
    assert listed(app, old) is None
    folder = app.vault / "phone" / "free-chats"
    until(lambda: [p.stem for p in folder.glob("*.json")] == [chat.id])
    said = json.loads((folder / f"{chat.id}.json").read_text())["messages"]
    assert [(m["from"], m["action"]) for m in said] == [("me", opened), ("claude", None)]

    late = app.put("chat_message", chat=old, text="which word?", pictures=[])
    assert app.ack(late) == DONE
    until(lambda: not chat.busy)
    assert [t["text"] for t in chat.turns] == ["the word is kiwi", "which word?"]
    assert app.ack(app.put("chat_model", chat=old, model="opus", effort="low")) == DONE
    assert chat.model == "opus"
    late = app.put("chat_message", chat=old, text="stall", pictures=[])
    assert app.ack(late) == DONE
    assert app.ack(app.put("stop_chat", chat=old)) == DONE
    assert not chat.busy
    state = written(app.hub)
    has_every_field(state)
    fits_together(state)


def test_an_answer_to_a_question_with_the_old_id(app: App) -> None:
    chat = app.new("hi", place="personal")
    old = chat.id
    until(lambda: not chat.busy)
    app.ack(app.put("move_chat", chat=old, account="personal"))
    until(lambda: chat.id != old)
    app.client.post(f"/chats/{old}/message", json={"text": "run ls"})
    until(lambda: chat.asking)
    until(lambda: listed(app, chat.id)["run"] == "asks")
    [request] = chat.asking
    from hubd import permits

    seen = permits.call_hash(chat.asking[request][2])
    answer = {"chat": old, "request": request, "hash": seen, "answer": "allow"}
    assert app.ack(app.put("permission", **answer)) == DONE


def test_it_waits_while_claude_answers_and_says_why(app: App) -> None:
    chat = app.new("stall", place="personal")
    until(lambda: chat.busy)
    tap = app.put("move_chat", chat=chat.id, account="personal")
    assert app.ack(tap) == ("waiting", "Claude is answering: it moves right after that")
    move = listed(app, chat.id)["move"]
    assert (move["to"], move["state"]) == ("personal", "waiting")
    until(lambda: written(app.hub)["acks"][tap]["result"] == "done")


def test_a_step(app: App) -> None:
    app.hub.runner.ended.add(SESSION)
    tap = app.put("move_chat", project="demo", step="103", account="personal")
    until(lambda: written(app.hub)["acks"].get(tap, {}).get("result") == "done")
    until(lambda: {s["step"]: s["account"] for s in written(app.hub)["steps"]}["103"] == "personal")
    assert app.hub.entry("demo", "103").step.account == "personal"


def test_refused_at_once_or_later(app: App) -> None:
    chat = app.new("hi", place="personal")
    until(lambda: not chat.busy)
    for what, why in (
        ({"chat": chat.id, "account": "claude"}, "it is in claude already"),
        ({"chat": chat.id, "account": "nobody"}, "there is no account nobody"),
        ({"chat": "x", "account": "personal"}, "no chat x"),
        (
            {"project": "demo", "step": "103", "account": "personal"},
            "step 103: its chat is open in a terminal: close it first",
        ),
    ):
        assert app.ack(app.put("move_chat", **what)) == ("refused", why)
    moves(app).files.fails = "personal cannot go on with it: too long"
    tap = app.put("move_chat", chat=chat.id, account="personal")
    until(lambda: written(app.hub)["acks"].get(tap, {}).get("result") == "refused")
    assert app.ack(tap) == ("refused", "personal cannot go on with it: too long")
    until(lambda: (listed(app, chat.id)["move"] or {}).get("state") == "refused")


def test_the_same_tap_again_after_a_restart_moves_once(app: App) -> None:
    chat = app.new("hi", place="personal")
    until(lambda: not chat.busy)
    tap = app.put("move_chat", chat=chat.id, account="personal")
    until(lambda: written(app.hub)["acks"].get(tap, {}).get("result") == "done")
    inbox = app.tmp / "state" / "phone.json"
    app.close()
    known = json.loads(inbox.read_text())
    known[tap]["result"] = None  # begun, and hubd stopped before it knew how it ended
    inbox.write_text(json.dumps(known))
    app.serve()
    app.arrives(tap, (app.tmp / "app" / f"{tap}.json").read_text())
    app.hub.tapped = True
    until(lambda: written(app.hub)["acks"].get(tap, {}).get("result") == "done")
    assert len(moves(app).all) == 1 and moves(app).files.carried == []


@pytest.mark.parametrize(
    "fields",
    [{}, {"chat": "a", "project": "p", "step": "1"}, {"project": "p"}, {"chat": "a", "step": "1"}],
)
def test_one_chat_and_no_more(fields: dict) -> None:
    tap_id = "20261226T100000Z-00000001"
    tap = {"version": 1, "id": tap_id, "made_at": "2026-12-26T10:00:00Z", "action": "move_chat"}
    with pytest.raises(Refused, match="a chat or a step, one of the two"):
        parse(tap_id, json.dumps(tap | fields | {"account": "claude"}))


def test_the_account_of_a_project(app: App) -> None:
    assert app.tap("project_account", project="demo", account="personal") == ("done", None)
    until(
        lambda: {p["id"]: p["account"] for p in written(app.hub)["projects"]}["demo"] == "personal"
    )
    for what, why in (
        ({"project": "demo", "account": "nobody"}, NOBODY),
        ({"project": "nope", "account": "claude"}, "no project nope"),
    ):
        assert app.tap("project_account", **what) == ("refused", why)
    late = app.put("project_account", ago=31, project="demo", account="claude")
    assert app.ack(late)[0] == "refused"
    assert app.hub.index.projects["demo"].account == "personal"


def test_a_new_chat_in_the_account_he_chose(app: App) -> None:
    where = {"project": None, "place": "personal", "model": None, "effort": None}
    tap = app.put("new_chat", **where, account="personal", text="hi", pictures=[])
    assert app.ack(tap) == ("done", None)
    [chat] = app.chats.chats.values()
    assert chat.account == "personal"
    until(lambda: listed(app, chat.id))
    assert listed(app, chat.id)["account"] == "personal"
    bad = app.put("new_chat", **where, account="nobody", text="hi", pictures=[])
    assert app.ack(bad) == ("refused", NOBODY)
    assert len(app.chats.chats) == 1
