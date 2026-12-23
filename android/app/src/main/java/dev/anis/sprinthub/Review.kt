package dev.anis.sprinthub

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.lazy.items
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.sp

/** One sprint with finished steps, on the Review tab. */
class ToReview(val project: Project, val group: Group, val done: List<Step>)

fun toReview(state: State?): List<ToReview> = state?.projects.orEmpty().flatMap { project ->
    project.groups.mapNotNull { group ->
        val done = group.steps.filter { it.state == "done" }.sortedBy { it.step }
        if (done.isEmpty()) null else ToReview(project, group, done)
    }
}

fun reviewLine(sprints: List<ToReview>): String {
    val waiting = sprints.sumOf { sprint -> sprint.done.count { !it.checked } }
    return when (waiting) {
        0 -> "No step waits for you"
        1 -> "1 step waits for you"
        else -> "$waiting steps wait for you"
    }
}

/** The button under a sprint: the first step Anis has not looked at. */
fun nextToRead(steps: List<Step>, taps: List<Tap>): Step? =
    steps.find { !it.checked && taps.waitingFor(it.project, it.step, it.sprint) == null }

/** What the chip of a finished step says. */
fun reviewWord(step: Step, taps: List<Tap>): String = when {
    taps.waitingFor(step.project, step.step, step.sprint) != null -> "sent"
    step.checked -> "checked"
    else -> "to read"
}

/** What became of the last tap on a step; null: nothing was sent. */
fun tapText(tap: Tap?): String? = when {
    tap == null -> null
    tap.waiting -> "Waiting for the laptop"
    tap.result == "done" -> "Done on the laptop"
    else -> "Refused: ${tap.reason}"
}

fun List<Tap>.lastFor(step: Step): Tap? = waitingFor(step.project, step.step, step.sprint)
    ?: lastOrNull { it.decides && it.project == step.project && it.step == step.step }
        // Done, and yet the step waits to be read: it ran again since, the tap was about its last result.
        ?.takeUnless { it.result == "done" && step.state == "done" && !step.checked }

private fun what(tap: Tap): String {
    val action = when (tap.action) {
        "checked" -> "checked"
        "changes" -> "changes"
        "approve_step" -> "approve"
        "approve_sprint" -> "approve"
        else -> tap.action
    }
    val on = tap.step ?: tap.sprint?.let { "sprint $it" }
    return "${listOfNotNull(tap.project, on).joinToString(" ")}: $action"
}

@Composable
fun Review(seen: Seen, folder: String, onReport: (String) -> Unit) {
    val phone = LocalPhone.current
    val sprints = toReview(seen.state)
    Screen(seen, folder) {
        // What was sent, also when its step is gone from the list: done or refused must be seen.
        // Messages are in their chat, answers and the plan where they were made.
        val sent = phone.taps.filter { it.decides }
        if (sent.isNotEmpty()) item(key = "sent") { SentCard(sent) }
        items(sprints, key = { "${it.project.id}/${it.group.sprint}" }) { SprintCard(it, onReport) }
        if (seen.state != null && sprints.isEmpty()) {
            item(key = "nothing") { Words("No finished step to look at.", color = Ink.soft) }
        }
    }
}

/** One card for all of them, so the list below does not move far. */
@Composable
private fun SentCard(taps: List<Tap>) {
    val phone = LocalPhone.current
    Card {
        for (tap in taps) {
            Column(Modifier.semantics(mergeDescendants = true) {}) {
                Words(what(tap), bold = true)
                val color = when {
                    tap.waiting -> Ink.soft
                    tap.result == "done" -> projectColor("g")
                    else -> Ink.orange
                }
                Words(tapText(tap)!!, color = color, size = 14.sp)
            }
        }
        val answered = taps.filter { !it.waiting }
        if (answered.isNotEmpty()) Button("OK") { answered.forEach { phone.dismiss(it.id) } }
    }
}

@Composable
private fun SprintCard(sprint: ToReview, onReport: (String) -> Unit) {
    val phone = LocalPhone.current
    val (project, group) = sprint.project to sprint.group
    Card {
        Head(
            project,
            listOfNotNull(project.name, group.sprint?.let { "sprint $it" }).joinToString(", "),
            group.total?.let { "${group.checked} of $it checked" } ?: "No sprint",
        )
        if (group.total != null) SprintBar(group)
        Column {
            for (step in sprint.done) StepRow(step, phone.taps, step === sprint.done.last()) { onReport(step.key) }
        }
        nextToRead(sprint.done, phone.taps)?.let { next ->
            Button("Read ${next.step}", main = true) { onReport(next.key) }
        }
        ApproveSprint(project, group)
    }
}

@Composable
private fun StepRow(step: Step, taps: List<Tap>, last: Boolean, onClick: () -> Unit) {
    val tap = taps.lastFor(step)?.takeIf { it.result != "done" }
    val word = reviewWord(step, taps)
    val mark = markOf(step)
    ItemRow(
        step.title,
        mark,
        step.step,
        end = word,
        endColor = if (word == "sent") Ink.soft else mark.color,
        under = tapText(tap),
        underColor = if (tap?.waiting == true) Ink.soft else Ink.orange,
        last = last,
        onClick = onClick,
    )
}
