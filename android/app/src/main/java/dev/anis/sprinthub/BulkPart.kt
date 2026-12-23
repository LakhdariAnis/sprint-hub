package dev.anis.sprinthub

import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue

/**
 * The report of the last finished step of a bulk run: [others] are the run's other steps still to read, [named] those
 * one tap checks, which are the ones whose report is on this phone.
 */
class BulkRead(val others: List<Step>, val named: List<Step>) {
    /** Still to read after the tap. */
    val left get() = others.count { it !in named }
}

fun bulkRead(project: Project, step: Step, taps: List<Tap>, onPhone: (Step) -> Boolean): BulkRead? {
    val steps = project.groups.flatMap { it.steps }.associateBy { it.step }
    for (bulk in project.bulk) {
        if (bulk.state == "running") continue
        val ran = bulk.steps.mapNotNull { steps[it] }.filter { it.state == "done" }
        if (ran.lastOrNull()?.step != step.step) continue
        val others = ran.dropLast(1).filter { toRead(it, taps) }
        if (others.isEmpty()) return null
        return BulkRead(others, (others + listOfNotNull(step.takeIf { toRead(it, taps) })).filter(onPhone))
    }
    return null
}

/** The fields of a `checked_steps`: each step with the result Anis looked at. */
fun checkedFields(project: String, steps: List<Step>): Map<String, Any?> =
    linkedMapOf("project" to project, "steps" to steps.associate { it.step to it.doneAt })

/** The other steps of the run, folded, above the report. */
@Composable
fun BulkPart(bulk: BulkRead, go: (String) -> Unit) {
    var open by rememberSaveable { mutableStateOf(false) }
    Rows {
        ItemRow(
            "${bulk.others.size} more from this bulk run",
            number = if (open) "[-]" else "[+]",
            last = !open,
        ) { open = !open }
        if (open) {
            bulk.others.forEachIndexed { n, step ->
                ItemRow(
                    step.title,
                    markOf(step),
                    step.step,
                    under = if (step in bulk.named) null else "report not on this phone",
                    last = n == bulk.others.lastIndex,
                ) { go("$REPORT:${step.key}") }
            }
        }
    }
}
