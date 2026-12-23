package dev.anis.sprinthub

import androidx.compose.runtime.Composable
import androidx.compose.ui.unit.sp

/** A step before it runs: what it will do. It cannot be started from the phone. */
@Composable
fun StepPage(seen: Seen, step: Step?, folder: String) = Screen(seen, folder) {
    if (step == null) {
        item(key = "gone") { Words("This step is not there any more.", color = Ink.soft) }
        return@Screen
    }
    step.about?.goal?.let { item(key = "goal") { Words(plain(it), size = 17.sp) } }
    step.blocked?.let { item(key = "blocked") { Warn("It cannot start yet: $it") } }
    val tasks = step.about?.tasks.orEmpty()
    if (tasks.isNotEmpty()) {
        heading("What Claude will do")
        item(key = "tasks") {
            Rows { tasks.forEachIndexed { n, task -> ItemRow(plain(task), Mark.WAITS, last = n == tasks.lastIndex) } }
        }
    }
    if (step.about == null && step.state == "todo") {
        item(key = "nothing") { Words("The laptop sent no plan for this step.", color = Ink.soft) }
    }
    if (step.state != "todo") item(key = "started") { Words("Now: ${stepText(step)}", color = Ink.soft) }
    if (step.chat != null || step.run != null) item(key = "chat") { ChatButton(step.key) }
}
