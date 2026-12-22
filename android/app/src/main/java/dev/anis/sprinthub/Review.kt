package dev.anis.sprinthub

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.items
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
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
        group.total?.takeIf { it > 0 }?.let { Bar(group.checked.toFloat() / it, projectColor(project.color)) }
        Column {
            for (step in sprint.done) StepRow(step, phone.taps) { onReport(step.key) }
        }
        nextToRead(sprint.done, phone.taps)?.let { next ->
            Button("Read ${next.step}", main = true) { onReport(next.key) }
        }
        ApproveSprint(project, group)
    }
}

@Composable
private fun StepRow(step: Step, taps: List<Tap>, onClick: () -> Unit) = Row(
    Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = onClick).heightIn(min = 48.dp).padding(vertical = 4.dp),
    Arrangement.spacedBy(10.dp),
    Alignment.CenterVertically,
) {
    Column(Modifier.weight(1f)) {
        Words("${step.step} ${step.title}", bold = true)
        val tap = taps.lastFor(step)
        when {
            tap != null && tap.result != "done" ->
                Words(tapText(tap)!!, color = if (tap.waiting) Ink.soft else Ink.orange, size = 14.sp)
            step.minutes != null -> Words("${step.minutes} min", color = Ink.soft, size = 14.sp)
        }
    }
    val word = reviewWord(step, taps)
    Chip(word, if (word == "checked") projectColor("g") else if (word == "to read") Ink.yellow else Ink.soft)
}
