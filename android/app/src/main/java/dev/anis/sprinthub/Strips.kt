package dev.anis.sprinthub

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.foundation.clickable
import androidx.compose.ui.semantics.Role
import java.time.ZoneId
import java.time.format.DateTimeFormatter

private val CLOCK = DateTimeFormatter.ofPattern("HH:mm")

/** What stands between the bar and the steps of a project: each thing that waits for Anis once. */
sealed interface Strip {
    /** The same thing keeps its key when another comes above it: an open question to him must not close. */
    val key: String

    /** What became of his taps, where no row can say it. */
    data class Told(val taps: List<Tap>) : Strip {
        override val key get() = "told"
    }

    /** Claude cannot start or work, or a lane waits. */
    data class Stuck(val need: Need) : Strip {
        override val key get() = "stuck ${need.key}"
    }

    /** [chat]: with the button to its chat. One step can ask more than one thing: the last one has it. */
    data class Ask(val question: Question, val chat: Boolean) : Strip {
        override val key get() = "ask ${question.step} ${question.text}"
    }
    data class Command(val need: Need) : Strip {
        override val key get() = "command ${need.key}"
    }

    /** [read]: the report to read after the run. */
    data class Run(val bulk: Bulk, val count: Int, val read: Step?) : Strip {
        override val key get() = "run ${bulk.sprint}"
    }
    data class Approve(val group: Group, val approval: Approval) : Strip {
        override val key get() = "approve ${group.sprint}"
    }
}

/** In the order of the page. */
fun strips(project: Project, taps: List<Tap>, link: Link): List<Strip> {
    val runs = project.bulk.mapNotNull { runStrip(project, it, taps) }
    val stopped = runs.filter { it.bulk.state == "stopped" }
    val others = project.needs.filter {
        when (it.kind) {
            "permission", "mail" -> false
            "check" -> false // its row says so
            "question" -> it.question == null // not a question this app can answer: at least it is shown
            "stopped" -> stopped.none { run -> run.bulk.sprint == it.sprint || run.bulk.step == it.step }
            else -> true
        }
    }
    val told = told(project, taps)
    val questions = project.needs.mapNotNull { it.question }.distinct()
    return listOfNotNull(told.takeIf { it.isNotEmpty() }?.let(Strip::Told)) +
        others.map(Strip::Stuck) +
        questions.map { asked -> Strip.Ask(asked, chat = asked === questions.last { it.step == asked.step }) } +
        project.needs.filter { it.kind == "permission" }.map(Strip::Command) +
        runs +
        project.groups.mapNotNull { group -> approval(project.id, group, taps, link)?.let { Strip.Approve(group, it) } }
}

/** What stands at the end of a step's chat: its questions, its waiting command, why it cannot go on. */
fun chatAsks(project: Project, step: String, taps: List<Tap>, link: Link): List<Strip> =
    strips(project, taps, link).mapNotNull { strip ->
        when (strip) {
            // It is in the chat already: no button to it.
            is Strip.Ask -> Strip.Ask(strip.question, chat = false).takeIf { strip.question.step == step }
            is Strip.Command -> strip.takeIf { it.need.step == step }
            is Strip.Stuck -> strip.takeIf { it.need.step == step }
            // An answer the laptop refused, whose question is gone.
            is Strip.Told -> strip.taps.filter { it.step == step && (it.action == "answer" || it.startsOrStops) }
                .takeIf { it.isNotEmpty() }?.let(Strip::Told)
            else -> null
        }
    }

/** Refused ones until he has seen why, and an approval from the tap to its answer: what it is about can be gone. */
private fun told(project: Project, taps: List<Tap>): List<Tap> {
    val own = taps.filter { it.project == project.id }
    return own.filter {
        it.decides && (it.result == "refused" || it.action.startsWith("approve")) ||
            it.startsOrStops && it.result == "refused"
    } +
        lostAnswers(own, project.needs)
}

/** Null: the run needs no word more than its rows. */
private fun runStrip(project: Project, bulk: Bulk, taps: List<Tap>): Strip.Run? {
    val steps = project.groups.flatMap { it.steps }.associateBy { it.step }
    val ran = bulk.steps.mapNotNull { steps[it] }.filter { it.state == "done" }
    return when (bulk.state) {
        "running" -> Strip.Run(bulk, ran.size, null)
        "done" -> ran.count { toRead(it, taps) }.takeIf { it > 1 }?.let { Strip.Run(bulk, it, ran.last()) }
        else -> {
            // The last run of a sprint stays in the file: this one is over when the step went on without it.
            val at = steps[bulk.step]
            val still = at != null && at.run == null && at.state != "done" ||
                project.needs.any { it.kind == "stopped" && it.sprint == bulk.sprint }
            if (still) Strip.Run(bulk, ran.size, null) else null
        }
    }
}

/** A line about the whole page, such as an old state. */
@Composable
fun Warn(text: String, color: Color = Ink.orange) = Words(
    text,
    Modifier
        .fillMaxWidth()
        .drawBehind { drawRect(color, size = Size(3.dp.toPx(), size.height)) }
        .padding(start = 13.dp, top = 2.dp, bottom = 2.dp),
    color,
    13.sp,
    mono = true,
)

/** A panel that says one thing; with [onClick] all of it is a button. */
@Composable
private fun Note(
    label: String,
    text: String,
    tint: Color = Ink.yellow,
    onClick: (() -> Unit)? = null,
    under: String? = null,
) = Column(
    (if (onClick == null) Modifier else Modifier.clip(Corner).clickable(role = Role.Button, onClick = onClick))
        .fillMaxWidth()
        .panel(tint)
        .semantics(mergeDescendants = true) {}
        .padding(14.dp),
    Arrangement.spacedBy(6.dp),
) {
    Words(label, color = tint, size = 13.sp, mono = true)
    Words(if (onClick == null) text else "$text ›", size = if (text.length > 60) 16.sp else 19.sp, bold = true)
    if (under != null) Words(under, color = Ink.soft, size = 15.sp)
}

@Composable
fun StripPanel(strip: Strip, project: Project, go: (String) -> Unit, here: String? = null) {
    // A tap on a panel goes to the step it is about, if the laptop sent it and Anis is not on it: [here].
    fun to(step: String?): (() -> Unit)? =
        project.groups.flatMap { it.steps }.find { it.step == step && step != here }?.let { { go(placeOf(it)) } }
    when (strip) {
        is Strip.Told -> ToldCard(strip.taps)
        is Strip.Stuck -> with(strip.need) {
            val label = when (kind) {
                "account" -> "cannot start"
                "stopped" -> "stopped"
                "question" -> "asks you"
                else -> "waits for you"
            }
            val color = if (kind == "account") Ink.red else Ink.yellow
            Note("! ${listOfNotNull(step, label).joinToString(" ")}", plain(text), color, to(step))
        }
        is Strip.Ask -> AskPanel("? ${strip.question.step} asks you", plain(strip.question.text)) {
            AnswerBox(strip.question)
            if (strip.chat) ChatButton("${project.id}/${strip.question.step}")
        }
        is Strip.Command -> Note(
            "! ${strip.need.step} waits for a permission",
            // In its chat this line is there only when the question itself is not: an older hubd, or too early.
            if (here == strip.need.step) "Answer it on the laptop" else "Read it and decide",
            onClick = to(strip.need.step),
        )
        is Strip.Run -> RunNote(strip, project, go, ::to)
        is Strip.Approve -> when (val approval = strip.approval) {
            is Approval.Blocked -> Note("sprint ${strip.group.sprint} cannot be approved yet", plain(approval.why), Ink.orange)
            is Approval.Offer -> AskPanel(
                "! all ${strip.group.total} steps are checked",
                "Sprint ${strip.group.sprint} is ready",
            ) { ApproveSprint(project, strip.group, approval) }
        }
    }
}

@Composable
private fun RunNote(strip: Strip.Run, project: Project, go: (String) -> Unit, toStep: (String?) -> (() -> Unit)?) {
    val bulk = strip.bulk
    when (bulk.state) {
        "running" -> {
            val done = "bulk run: ${strip.count} of ${bulk.steps.size} steps done"
            val wait = bulk.wait
            if (wait == null) {
                Warn(done, Ink.blue)
            } else {
                // Nothing for Anis to do: no mark.
                val since = wait.since.atZoneSameInstant(ZoneId.systemDefault()).format(CLOCK)
                Note(waitLine(wait), plain(wait.reason), Ink.blue, toStep(wait.step), "since $since, $done")
            }
        }
        "done" -> Note("! bulk run done, ${strip.count} steps to read", "Read the last one, ${strip.read!!.step}", onClick = {
            go("$REPORT:${project.id}/${strip.read.step}")
        })
        else -> Note(
            "! bulk run stopped" + bulk.step?.let { " at $it" }.orEmpty(),
            plain(bulk.why ?: "The laptop does not say why."),
            onClick = toStep(bulk.step),
        )
    }
}

private fun what(tap: Tap): String {
    if (!tap.decides) return refusedWhat(tap)
    val action = when (tap.action) {
        "approve_step", "approve_sprint" -> "approve"
        "checked_steps" -> "checked"
        else -> tap.action
    }
    return "${tap.step ?: tap.steps.sorted().joinToString().ifEmpty { null } ?: tap.sprint?.let { "sprint $it" }.orEmpty()}: $action"
}

/** One card for all of them, so the page below does not move far. */
@Composable
private fun ToldCard(taps: List<Tap>) {
    val phone = LocalPhone.current
    Card {
        for (tap in taps) {
            Column(Modifier.semantics(mergeDescendants = true) {}) {
                Words(what(tap), bold = true)
                val color = when {
                    tap.waiting -> Ink.yellow
                    tap.result == "done" -> Ink.green
                    else -> Ink.orange
                }
                Words(tapText(tap)!!, color = color, size = 14.sp)
            }
        }
        val answered = taps.filter { !it.waiting }
        if (answered.isNotEmpty()) Button("OK") { answered.forEach { phone.dismiss(it.id) } }
    }
}
