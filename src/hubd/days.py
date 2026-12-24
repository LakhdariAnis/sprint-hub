"""A day's plan against the steps: which goal a lane may have, its steps and its minutes (901)."""

from datetime import date, datetime, time, timedelta
from statistics import median

from hubd.bulk import id_order
from hubd.model import DayPlan, DayProject, State, Step
from hubd.states import InvalidTransition
from hubd.vault import Index, StepEntry

OPEN = (State.todo, State.changes, State.doing)  # a lane's steps; a goal is one, or done today
MINUTES = 13  # per step, while a project has no recorded run
WITH_ME = 2  # more `with-me` lanes than this warns, never blocks


def project_steps(index: Index, project: str) -> list[StepEntry]:
    return sorted(
        (e for e in index.steps if e.project == project), key=lambda e: id_order(e.step.step)
    )


def current_sprint(index: Index, project: str) -> int | None:
    """The lowest sprint with an open step; none open: the lowest not approved yet, or None.

    A sprint all done waits for its review: the work of the day is in the next one.
    A parallel sprint is never the day's: it runs beside it, started with a bulk run (1203).
    """
    settings = index.projects.get(project)
    beside = settings.parallel if settings else []
    mine = [
        e.step
        for e in index.steps
        if e.project == project and e.step.sprint and e.step.sprint not in beside
    ]
    left = [s.sprint for s in mine if s.state in OPEN] or [
        s.sprint for s in mine if s.state != State.approved
    ]
    return min(left, default=None)


def done_on(step: Step, day: date, states: tuple[State, ...] = (State.done,)) -> bool:
    """In `states` (done), and its last run ended on `day`.

    shortcut: a step marked done outside hubd has no run end; it counts by its last run start.
    """
    if step.state not in states or not step.runs:
        return False
    run = step.runs[-1]
    return (run.started + timedelta(minutes=run.minutes or 0)).date() == day


def check(index: Index, plan: DayPlan, today: date) -> None:
    """Refuse a lane whose project is unknown or whose goal is not a step it may end at."""
    for lane in plan.projects:
        if lane.project not in index.projects:
            raise InvalidTransition(f"no project {lane.project}")
        sprint = current_sprint(index, lane.project)
        entry = next(
            (e for e in project_steps(index, lane.project) if e.step.step == lane.goal), None
        )
        if entry is None:
            raise InvalidTransition(f"{lane.project} has no step {lane.goal}")
        if entry.step.sprint in index.projects[lane.project].parallel:
            raise InvalidTransition(
                f"{lane.project} {lane.goal} is in the parallel sprint {entry.step.sprint}: "
                "start it with a bulk run, a day lane does not take it"
            )
        if done_on(entry.step, today):
            continue
        if entry.step.sprint != sprint:
            raise InvalidTransition(
                f"{lane.project} {lane.goal} is in sprint {entry.step.sprint}, "
                f"not the current sprint {sprint}"
            )
        if entry.step.state not in OPEN:
            raise InvalidTransition(
                f"{lane.project} {lane.goal} is {entry.step.state}: a goal is todo, changes, "
                "doing or done today"
            )


def lane_steps(index: Index, lane: DayProject) -> list[StepEntry]:
    """The open steps of the current sprint, in id order, from the first open one to the goal."""
    sprint, goal = current_sprint(index, lane.project), id_order(lane.goal)
    return [
        e
        for e in project_steps(index, lane.project)
        if e.step.sprint == sprint and e.step.state in OPEN and id_order(e.step.step) <= goal
    ]


def step_minutes(index: Index, project: str) -> float:
    """The median agent minutes of the project's steps that have a recorded run."""
    spent = [
        sum(r.minutes or 0 for r in e.step.runs)
        for e in index.steps
        if e.project == project and any(r.minutes for r in e.step.runs)
    ]
    return median(spent) if spent else MINUTES


def view(index: Index, plan: DayPlan) -> dict:
    """The plan as clients see it: each lane with its steps and minutes, and the warning."""
    lanes = []
    for lane in plan.projects:
        steps = lane_steps(index, lane)
        lanes.append(
            lane.model_dump()
            | {
                "steps": [{"step": e.step.step, "title": e.step.title} for e in steps],
                "minutes": round(len(steps) * step_minutes(index, lane.project)),
            }
        )
    with_me = sum(lane.mode == "with-me" for lane in plan.projects)
    warn = f"{with_me} projects with me: more than {WITH_ME}" if with_me > WITH_ME else None
    return plan.model_dump(mode="json") | {"projects": lanes, "warn": warn}


def strip(index: Index, plan: DayPlan) -> list[dict]:
    """The evening strip of a day (905): each lane, then each other project that ran that day.

    `done` = steps whose last run ended on the day; `planned` = done + the lane's open steps.
    `own` = the time Anis set (None: not yet).
    """
    day = plan.date
    done = {name: 0 for name in index.projects}
    for e in index.steps:
        if e.project in done and done_on(e.step, day, (State.done, State.approved)):
            done[e.project] += 1
    ran = {
        e.project
        for e in index.steps
        if e.project in done and any(r.started.date() == day for r in e.step.runs)
    }
    rows = [
        (lane.project, chr(ord("A") + i), done[lane.project] + len(lane_steps(index, lane)))
        for i, lane in enumerate(plan.projects)
        if lane.project in index.projects
    ]
    lane_names = {r[0] for r in rows}
    rows += [  # not in the plan: started by hand
        (name, None, done[name])
        for name in sorted((ran | {n for n in done if done[n]}) - lane_names)
    ]
    return [
        {
            "project": name,
            "name": index.projects[name].name,
            "letter": letter,
            "done": min(done[name], planned),
            "planned": planned,
            "own": plan.own_time.get(name),
        }
        for name, letter, planned in rows
    ]


def candidates(index: Index, day: date) -> list[dict]:
    """Every project not archived: its sprint, its open steps, its mode and goal of the last day.

    The last day = the newest day file before `day` that has the project.
    A goal of `day`'s own plan already done that day stays listed: saving again keeps its lane.
    """
    before = sorted((d for d in index.days if d < day), reverse=True)
    plan = index.days.get(day)
    saved = {p.project: p.goal for p in plan.projects} if plan else {}
    out = []
    for name, project in index.projects.items():
        if project.archived:
            continue
        sprint = current_sprint(index, name)
        last = next((p for d in before for p in index.days[d].projects if p.project == name), None)
        steps = [
            {"step": e.step.step, "title": e.step.title, "state": e.step.state}
            for e in project_steps(index, name)
            if (e.step.sprint == sprint and e.step.state in OPEN)
            or (e.step.step == saved.get(name) and done_on(e.step, day))
        ]
        out.append(
            {
                "project": name,
                "name": project.name,
                "sprint": sprint,
                "steps": steps,
                "minutes": round(step_minutes(index, name)),  # per step, for a day not saved yet
                "mode": last.mode if last else None,
                "goal": last.goal if last else None,
            }
        )
    return out


def shifts(plan: DayPlan) -> list[tuple[datetime, datetime, str]]:
    """The day's shifts as (start, end, name), in order; one ending at or before its start ends
    the next day (`22-01`)."""
    out = []
    for name, span in plan.shifts.items():
        a, b = (int(h) for h in span.split("-"))
        start = datetime.combine(plan.date, time(a))
        end = datetime.combine(plan.date, time()) + timedelta(hours=b)  # `24` is midnight
        out.append((start, end if end > start else end + timedelta(days=1), name))
    return sorted(out)


def shift_at(plan: DayPlan, now: datetime) -> tuple[str, datetime] | None:
    """The shift `now` is in: its name and end; None outside every shift."""
    return next(((name, end) for start, end, name in shifts(plan) if start <= now < end), None)


def in_shift(plan: DayPlan, now: datetime) -> bool:
    return shift_at(plan, now) is not None


def next_shift(plan: DayPlan, now: datetime) -> datetime | None:
    """When the day's next shift opens; None when none is left."""
    return next((start for start, _, _ in shifts(plan) if start > now), None)
