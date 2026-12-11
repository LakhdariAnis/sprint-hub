from datetime import datetime
from itertools import product

import pytest

from hubd.model import State, Step
from hubd.states import Actor, Event, InvalidTransition, transition

# Written out by hand from the diagram, not read from TABLE, so a wrong TABLE fails here.
ALLOWED = {
    (State.todo, Event.start, Actor.daemon): State.doing,
    (State.changes, Event.start, Actor.daemon): State.doing,
    (State.doing, Event.run_ended, Actor.daemon): State.done,
    (State.done, Event.approve, Actor.me): State.approved,
    (State.done, Event.request_changes, Actor.me): State.changes,
    (State.done, Event.reopen, Actor.daemon): State.doing,
    (State.doing, Event.reset, Actor.me): State.todo,
    (State.done, Event.reset, Actor.me): State.todo,
    (State.changes, Event.reset, Actor.me): State.todo,
    (State.todo, Event.mark_done, Actor.me): State.done,
    (State.changes, Event.mark_done, Actor.me): State.done,
    (State.todo, Event.tick, Actor.me): State.doing,
    (State.changes, Event.tick, Actor.me): State.doing,
    (State.done, Event.tick, Actor.me): State.doing,
    (State.doing, Event.all_ticked, Actor.me): State.done,
}
# Pairs that are moves, but only for the other actor.
WRONG_ACTOR = {(s, e) for s, e, _ in ALLOWED}

ALL = list(product(State, Event, Actor))


@pytest.mark.parametrize(("state", "event", "actor"), ALL)
def test_every_combination(state: State, event: Event, actor: Actor) -> None:
    step = Step(step="106", title="x", state=state)
    if (state, event, actor) in ALLOWED:
        moved = transition(step, event, actor)
        assert moved.state == ALLOWED[(state, event, actor)]
        assert moved.model_dump(exclude={"state", "checked"}) == step.model_dump(
            exclude={"state", "checked"}
        )
    else:
        with pytest.raises(InvalidTransition) as err:
            transition(step, event, actor)
        if (state, event) in WRONG_ACTOR:
            assert f"'{actor}' cannot '{event}'" in err.value.reason
        else:
            assert f"no '{event}' from '{state}'" in err.value.reason
    assert step.state == state  # input never changed


def test_checked_is_cleared_by_a_move_but_approve() -> None:
    at = datetime(2026, 12, 11, 10, 0)
    step = Step(step="106", title="x", state=State.done, checked=at)
    assert transition(step, Event.approve, Actor.me).checked == at
    assert transition(step, Event.request_changes, Actor.me).checked is None
    assert transition(step, Event.reopen, Actor.daemon).checked is None
