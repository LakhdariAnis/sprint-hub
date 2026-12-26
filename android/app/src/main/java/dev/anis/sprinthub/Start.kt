package dev.anis.sprinthub

import java.time.Duration
import java.time.OffsetDateTime

/** What can be started and stopped from the phone, as docs/phone-format.md says under `state.json`. */

/** hubd does a start or a stop only this long after the tap. */
private val SOON: Duration = Duration.ofMinutes(30)

private val STARTS = setOf("start_step", "start_bulk")
private val STOPS = setOf("stop_step", "stop_bulk")

val Tap.startsOrStops get() = action in STARTS || action in STOPS || action == "done_step"

/** On its way: the laptop can still do it. */
fun Tap.onItsWay(now: OffsetDateTime) = waiting && Duration.between(madeAt, now) < SOON

/** A start or a go on of Claude's. */
private fun toStart(step: Step) =
    step.by != "me" && (step.run == "gone" || step.run == null && (step.state == "todo" || step.state == "changes"))

/** Why a tap cannot start this step now, in the words of its page; null: it can. */
fun whyNotStart(group: Group, step: Step): String? = when {
    step.by == "me" -> "you do this one yourself"
    step.run != null && step.run != "gone" -> "already running"
    step.blocked != null -> step.blocked
    group.busy != null && group.busy != step.step -> "${group.busy} has the folder"
    else -> null
}

/** Why a bulk run cannot take this step after those [ticked] before it; null: it can. */
fun whyNotBulk(group: Group, step: Step, ticked: List<String>): String? {
    val waits = group.needs[step.step].orEmpty()
    val with = group.withMe[step.step]
    return when {
        step.by == "me" -> "you do this one yourself"
        step.run != null && step.run != "gone" -> "already running"
        with != null -> if (with == "Bulk: no") "with you" else "with you: $with"
        step.blocked != null && (waits.isEmpty() || !ticked.containsAll(waits)) -> step.blocked
        // The first of the run takes the folder.
        group.busy != null && group.busy != (ticked.firstOrNull() ?: step.step) -> "${group.busy} has the folder"
        else -> null
    }
}

/** The steps the sheet of a bulk run shows: all of the sprint that are still to do. */
fun bulkRows(group: Group): List<Step> = group.steps.filter { it.run != null || it.state == "todo" || it.state == "changes" }

/** Of [wanted] those a run can take, in the order of the sprint. */
fun bulkPick(group: Group, wanted: Set<String>): List<String> =
    bulkRows(group).fold(emptyList()) { ticked, step ->
        if (step.step in wanted && whyNotBulk(group, step, ticked) == null) ticked + step.step else ticked
    }

private fun bulkOf(project: Project, group: Group) = project.bulk.find { it.sprint == group.sprint && it.state == "running" }

/** The steps a running bulk run has not come to. */
fun inLine(project: Project, group: Group): List<String> {
    val steps = group.steps.associateBy { it.step }
    return bulkOf(project, group)?.steps.orEmpty().filter { steps[it]?.let { s -> s.run == null && s.state != "done" } == true }
}

/** One button under the steps of a sprint. */
sealed interface Act {
    val text: String
    val mark: String get() = ">"

    data class Stop(val step: String) : Act {
        override val text get() = "stop $step"
        override val mark get() = "[=]"
    }

    /** [running]: the step that runs now, [queued]: those that would not start any more. */
    data class StopRun(val sprint: Int, val running: String?, val queued: List<String>) : Act {
        override val text get() = "stop " + listOfNotNull(running, named(queued)).joinToString(", then ")
        override val mark get() = "[=]"
    }

    data class GoOn(val step: Step) : Act {
        override val text get() = "go on ${step.step}"
    }

    /** Opens the sheet with these ticked. */
    data class Run(val sprint: Int, val steps: List<String>) : Act {
        override val text get() = "run " + named(steps, " ")
    }
}

/** A long run must still fit on a button. */
private fun named(steps: List<String>, between: String = ", "): String =
    if (steps.size <= 4) steps.joinToString(between)
    else steps.take(3).joinToString(between) + " and ${steps.size - 3} more"

/** At most two: stop or go on, then run. None that cannot work. */
fun acts(project: Project, group: Group, taps: List<Tap>, link: Link, now: OffsetDateTime): List<Act> {
    if (link != Link.READY || !group.starts) return emptyList()
    val own = taps.filter { it.project == project.id && it.onItsWay(now) }
    val ids = group.steps.map { it.step }.toSet()
    val running = group.steps.find { it.run == "running" || it.run == "asks" }
    val queued = inLine(project, group)
    val sprint = group.sprint
    if (sprint != null && queued.isNotEmpty()) {
        return if (own.any { it.action == "stop_bulk" && it.sprint == sprint }) emptyList()
        else listOf(Act.StopRun(sprint, running?.step, queued))
    }
    val stopping = own.any { it.action in STOPS && (it.step == running?.step || sprint != null && it.sprint == sprint) }
    val stop = running?.takeUnless { stopping }?.let { Act.Stop(it.step) }
    // One start at a time: the next one depends on what the laptop does with it.
    val starting = own.any { it.action in STARTS && (it.step in ids || it.steps.any(ids::contains)) }
    if (running != null || starting) return listOfNotNull(stop)
    val goOn = group.steps.find { it.run == "gone" && whyNotStart(group, it) == null }?.let { Act.GoOn(it) }
    val pick = if (sprint == null || group.bulkNo != null) emptyList() else bulkPick(group, ids)
    val run = pick.takeIf { it.isNotEmpty() && it != listOfNotNull(goOn?.step?.step) }?.let { Act.Run(sprint!!, it) }
    return listOfNotNull(goOn, run)
}

/** Why there is no bulk button, when the reason is the sprint's and no row can say it. */
fun noBulkText(project: Project, group: Group): String? {
    val why = group.bulkNo ?: return null
    if (bulkOf(project, group) != null || group.steps.none(::toStart)) return null
    return "No bulk run: $why"
}

/** The step's own start button, on its page and in its chat. */
fun canStart(project: Project, group: Group, step: Step, taps: List<Tap>, link: Link, now: OffsetDateTime): Boolean =
    link == Link.READY && group.starts && toStart(step) && whyNotStart(group, step) == null &&
        step.step !in inLine(project, group) && startTap(step, group, taps, now) == null &&
        taps.none { it.action == "done_step" && it.project == step.project && it.step == step.step && it.onItsWay(now) }

/** A start of this step, or of one of its sprint, that is on its way. */
private fun startTap(step: Step, group: Group, taps: List<Tap>, now: OffsetDateTime): Tap? {
    val ids = group.steps.map { it.step }
    return taps.find {
        it.project == step.project && it.action in STARTS && it.onItsWay(now) &&
            (it.step in ids || it.steps.any(ids::contains))
    }
}

fun canStop(step: Step, group: Group, taps: List<Tap>, link: Link, now: OffsetDateTime): Boolean =
    link == Link.READY && group.starts && (step.run == "running" || step.run == "asks") &&
        taps.none { it.project == step.project && it.step == step.step && it.action == "stop_step" && it.onItsWay(now) }

/** Also a step whose chat is only still open, or that was done without hubd. Not while Claude asks: that comes first. */
fun canMarkDone(project: Project, group: Group, step: Step, taps: List<Tap>, link: Link, now: OffsetDateTime): Boolean =
    link == Link.READY && group.starts && step.by != "me" && step.state in setOf("todo", "changes", "doing") &&
        step.run != "asks" && step.step !in inLine(project, group) && startTap(step, group, taps, now) == null &&
        taps.none { it.project == step.project && it.step == step.step && it.startsOrStops && it.onItsWay(now) }

/** With the state he saw: hubd refuses it when the step went on meanwhile. */
fun stepDoneFields(step: Step): Map<String, Any?> = stepStartFields(step) + ("state" to step.state)

/** What the row of a step says about a tap or a run, in place of its own mark and line. */
class RowNow(val mark: Mark, val under: String?)

fun rowNow(project: Project, group: Group, step: Step, taps: List<Tap>, now: OffsetDateTime): RowNow {
    val own = taps.filter { it.project == project.id && it.waiting }
    fun about(tap: Tap) = tap.step == step.step || step.step in tap.steps
    val start = own.lastOrNull { it.action in STARTS && about(it) && step.run.let { run -> run == null || run == "gone" } }
    val stop = own.any {
        step.run != null && step.run != "gone" &&
            (it.action == "stop_step" && about(it) || it.action == "stop_bulk" && it.sprint == group.sprint)
    }
    val done = step.state != "done" && own.any { it.action == "done_step" && about(it) }
    return when {
        done -> RowNow(markOf(step), "done $NOT_SEEN")
        start != null -> RowNow(Mark.SENT, if (start.onItsWay(now)) NOT_SEEN else TOO_LATE)
        stop -> RowNow(markOf(step), "stop $NOT_SEEN")
        step.step in inLine(project, group) -> RowNow(Mark.IN_LINE, Mark.IN_LINE.words)
        step.state == "todo" && step.run == null && step.blocked == null && step.step in group.withMe ->
            RowNow(Mark.WAITS, "with you")
        else -> RowNow(markOf(step), rowUnder(step))
    }
}

const val NOT_SEEN = "sent, not seen by the laptop yet"
const val TOO_LATE = "not seen by the laptop in time, tap again"

fun stepStartFields(step: Step): Map<String, Any?> = linkedMapOf("project" to step.project, "step" to step.step)

fun bulkStartFields(project: String, sprint: Int, steps: List<String>): Map<String, Any?> =
    linkedMapOf("project" to project, "sprint" to sprint, "steps" to steps)

fun bulkStopFields(project: String, sprint: Int, stopRunning: Boolean): Map<String, Any?> =
    linkedMapOf("project" to project, "sprint" to sprint, "running" to if (stopRunning) "stop" else "finish")
