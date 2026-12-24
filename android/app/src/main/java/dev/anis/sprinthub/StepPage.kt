package dev.anis.sprinthub

import androidx.compose.runtime.Composable
import androidx.compose.ui.unit.sp

/** Who does it. [mode] is that of the day plan when the step is a goal there, else null. */
fun whoText(by: String, mode: String?): String = when {
    by == "me" -> "You do this one yourself."
    mode == "with-me" -> "Claude does it with you: it will ask you things."
    mode == "alone" -> "Claude does it alone: it needs nothing from you."
    else -> "Claude does it."
}

/** Under the title of the page of a step that is not running. */
fun planLine(step: Step): String = "${step.step}, ${if (step.state == "todo") "not started" else stepText(step)}"

/** A step before it runs: what it will do. Its start button stands under the page, see [StartBar]. */
@Composable
fun StepPage(seen: Seen, step: Step?, folder: String) = Screen(seen, folder) {
    if (step == null) {
        item(key = "gone") { Words("This step is not there any more.", color = Ink.soft) }
        return@Screen
    }
    step.about?.goal?.let { item(key = "goal") { Words(plain(it), size = 17.sp) } }
    val project = seen.state?.projects?.find { it.id == step.project }
    val group = project?.groups?.find { it.sprint == step.sprint }
    val why = if (group?.starts == true) {
        whyNotStart(group, step).takeIf { step.by != "me" }
            ?: "a bulk run has it in line".takeIf { step.step in inLine(project, group) }
    } else {
        step.blocked
    }
    // Just started: the page stands until the chat opens, and nothing is wrong.
    why?.takeIf { step.run == null || step.run == "gone" }?.let { item(key = "blocked") { Warn("It cannot start yet: $it.") } }
    val tasks = step.about?.tasks.orEmpty()
    if (tasks.isNotEmpty()) {
        heading(if (step.by == "me") "What you will do" else "What Claude will do")
        item(key = "tasks") {
            Rows { tasks.forEachIndexed { n, task -> ItemRow(plain(task), Mark.WAITS, last = n == tasks.lastIndex) } }
        }
    }
    if (step.about == null && step.state == "todo") {
        item(key = "nothing") { Words("The laptop sent no plan for this step.", color = Ink.soft) }
    }
    val lane = seen.state?.plan.orEmpty().flatMap { it.lanes }.find { it.project == step.project && it.goal == step.step }
    heading("How")
    item(key = "who") { Words(whoText(step.by, lane?.mode), color = Ink.soft) }
    if (step.chat != null || step.run != null) item(key = "chat") { ChatButton(step.key) }
}
