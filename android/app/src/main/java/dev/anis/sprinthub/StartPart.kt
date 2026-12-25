package dev.anis.sprinthub

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.time.OffsetDateTime

/** The buttons under the steps of a sprint: stop or go on, and run. */
@Composable
fun ActButtons(project: Project, group: Group, acts: List<Act>, note: String?) {
    val phone = LocalPhone.current
    // Which sheet is open, by the mark of its button: a new state can change the text.
    var sheet by rememberSaveable(project.id, group.sprint) { mutableStateOf<String?>(null) }
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        if (acts.isNotEmpty()) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                for (act in acts) {
                    val stops = act.mark == "[=]"
                    Button(act.text, Modifier.weight(1f), color = if (stops) Ink.red else Ink.blue, mark = act.mark) {
                        if (act is Act.GoOn) phone.send("start_step", stepStartFields(act.step))
                        else sheet = act::class.simpleName
                    }
                }
            }
        }
        if (note != null) Words(note, color = Ink.soft, size = 14.sp)
    }
    val open = acts.find { it::class.simpleName == sheet } ?: return
    val close = { sheet = null }
    when (open) {
        is Act.Stop -> StopSheet(project, group, open.step, close)
        is Act.StopRun -> StopRunSheet(project, open, close)
        is Act.Run -> BulkSheet(project, group, close)
        is Act.GoOn -> {}
    }
}

/** It asks once. */
@Composable
fun StopSheet(project: Project, group: Group, step: String, close: () -> Unit) {
    val phone = LocalPhone.current
    val inRun = project.bulk.any { it.sprint == group.sprint && it.state == "running" }
    Sheet("Stop $step?", close) {
        Words(
            "Claude stops now. What it wrote stays, and you can go on later in the same chat." +
                if (inRun) " The bulk run stops too." else "",
        )
        Button("stop", main = true, color = Ink.red, mark = "[=]") {
            close()
            phone.send("stop_step", linkedMapOf("project" to project.id, "step" to step))
        }
        val open = group.steps.find { it.step == step }
        if (open != null && canMarkDone(project, group, open, phone.taps, phone.link, OffsetDateTime.now())) {
            Words("Is its work finished, and only the chat still open?")
            Button("mark done", color = Ink.green, mark = "[x]") {
                close()
                phone.send("done_step", stepDoneFields(open))
            }
        }
        Button("No", onClick = close)
    }
}

@Composable
private fun StopRunSheet(project: Project, act: Act.StopRun, close: () -> Unit) {
    val phone = LocalPhone.current
    fun stop(running: Boolean) {
        close()
        phone.send("stop_bulk", bulkStopFields(project.id, act.sprint, running))
    }
    Sheet("Stop the bulk run?", close) {
        val queued = act.queued.joinToString()
        Words("$queued will not start." + act.running?.let { " And $it, that runs now?" }.orEmpty())
        if (act.running == null) {
            Button("stop", main = true, color = Ink.red, mark = "[=]") { stop(false) }
        } else {
            Button("${act.running} finishes", main = true, color = Ink.red) { stop(false) }
            Button("stop ${act.running} too", color = Ink.red) { stop(true) }
        }
    }
}

/** Tick the steps and start them. A row that cannot be ticked says why; the model is the step file's. */
@Composable
private fun BulkSheet(project: Project, group: Group, close: () -> Unit) {
    val phone = LocalPhone.current
    val sprint = group.sprint ?: return
    var off by rememberSaveable(project.id, sprint) { mutableStateOf(listOf<String>()) }
    val rows = bulkRows(group)
    val ticked = bulkPick(group, rows.map { it.step }.toSet() - off.toSet())
    Sheet("Run one after the other", close) {
        Column {
            rows.forEachIndexed { n, step ->
                val before = rows.take(n).map { it.step }.filter { it in ticked }
                val why = whyNotBulk(group, step, before)
                val flip: () -> Unit = { off = if (step.step in off) off - step.step else off + step.step }
                ItemRow(
                    step.title,
                    number = step.step,
                    end = group.models[step.step],
                    under = why,
                    last = n == rows.lastIndex,
                    on = step.step in ticked,
                    role = Role.Checkbox,
                    onClick = flip.takeIf { why == null },
                )
            }
        }
        // Here it changes what he does: what is left of the account the run uses.
        project.account?.let { name ->
            val account = LocalUsage.current.find { it.name == name }
            val now = OffsetDateTime.now()
            val color = when {
                accountOld(account?.at, now) -> Ink.soft
                worst(account, now) == "full" -> Ink.red
                worst(account, now) == "warn" -> Ink.yellow
                else -> Ink.text
            }
            Words(accountLine(name, account, now), color = color, size = 14.sp, mono = true)
        }
        if (ticked.isEmpty()) {
            Words("Tick a step first.", color = Ink.soft, size = 14.sp)
        } else {
            Button("start ${count(ticked.size, "step")}", main = true, color = Ink.blue, mark = ">") {
                close()
                phone.send("start_bulk", bulkStartFields(project.id, sprint, ticked))
            }
        }
    }
}

/** The one start button of a step, or what became of the tap on it. [told]: also why the laptop refused it. */
@Composable
fun StartBar(project: Project, group: Group, step: Step, now: OffsetDateTime, told: Boolean = false) {
    val phone = LocalPhone.current
    val can = canStart(project, group, step, phone.taps, phone.link, now)
    val tap = phone.taps.lastOrNull {
        it.project == project.id && it.startsOrStops && (it.step == step.step || step.step in it.steps)
    }
    // A stop that is on its way, while the step still runs.
    val row = rowNow(project, group, step, phone.taps, now)
    val line = row.under?.takeIf { tap?.waiting == true && (row.mark == Mark.SENT || it.startsWith("stop") || it.startsWith("done")) }
    val refused = tap?.takeIf { told && it.result == "refused" }
    // A run that goes has it behind its stop button.
    val markable = step.run != "running" && canMarkDone(project, group, step, phone.taps, phone.link, now)
    var marking by rememberSaveable(step.key) { mutableStateOf(false) }
    if (marking && markable) DoneSheet(step) { marking = false }
    if (!can && !markable && line == null && refused == null) return
    Column(Modifier, Arrangement.spacedBy(8.dp)) {
        if (line != null) Words(line, color = Ink.yellow, size = 14.sp)
        if (refused != null) {
            Words("Refused: ${refused.reason}", color = Ink.orange, size = 14.sp)
        }
        if (can || markable) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (can) {
                    val word = if (step.state == "todo" && step.run == null) "start" else "go on"
                    Button("$word ${step.step}", Modifier.weight(1f), main = true, color = Ink.blue, mark = ">") {
                        phone.send("start_step", stepStartFields(step))
                    }
                }
                if (markable) Button("mark done", Modifier.weight(1f), color = Ink.green, mark = "[x]") { marking = true }
            }
        }
    }
}

/** It asks once. */
@Composable
private fun DoneSheet(step: Step, close: () -> Unit) {
    val phone = LocalPhone.current
    Sheet("Mark ${step.step} done?", close) {
        Words(
            (if (step.state == "doing") "Its run ends here." else "For work that was done without sprint-hub.") +
                " The step then waits for your check.",
        )
        Button("mark done", main = true, color = Ink.green, mark = "[x]") {
            close()
            phone.send("done_step", stepDoneFields(step))
        }
        Button("No", onClick = close)
    }
}
