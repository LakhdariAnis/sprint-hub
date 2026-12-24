package dev.anis.sprinthub

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/** The longest text a tap can carry and stay under the 32 KB of an inbox file. */
const val MOST_TEXT = 8000

/** What the bar under a report offers. */
data class Choices(val checked: Boolean, val changes: Boolean)

/** Only a finished step that has nothing on its way can be decided. */
fun choices(step: Step, link: Link, taps: List<Tap>): Choices {
    val open = step.state == "done" && link == Link.READY &&
        taps.waitingFor(step.project, step.step, step.sprint) == null
    return Choices(checked = open && !step.checked, changes = open)
}

fun stepFields(step: Step): Map<String, Any?> =
    linkedMapOf("project" to step.project, "step" to step.step, "done_at" to step.doneAt)

/** What became of the last tap on a step; null: nothing was sent. */
fun tapText(tap: Tap?): String? = when {
    tap == null -> null
    tap.waiting -> "Waiting for the laptop"
    tap.result == "done" -> "Done on the laptop"
    else -> "Refused: ${tap.reason}"
}

fun List<Tap>.lastFor(step: Step): Tap? = waitingFor(step.project, step.step, step.sprint)
    ?: lastOrNull { it.decides && it.project == step.project && (it.step == step.step || step.step in it.steps) }
        // Done, and yet the step waits to be read: it ran again since, the tap was about its last result.
        ?.takeUnless { it.result == "done" && step.state == "done" && !step.checked }

/** *Checked* and *Ask changes*, at the bottom of a report. */
@Composable
fun DecideBar(
    step: Step,
    eachStep: Boolean = false,
    bulk: BulkRead? = null,
    /** Opens with the field of *Ask changes*, then [onAsked]. */
    askNow: Boolean = false,
    onAsked: () -> Unit = {},
    onChecked: () -> Unit = {},
) {
    val phone = LocalPhone.current
    val tap = phone.taps.lastFor(step)
    val offer = choices(step, phone.link, phone.taps)
    val unpaired = if (step.state == "done") linkText(phone.link) else null
    val problem = phone.problem
    // Nothing to say and nothing to do: the whole screen is the report.
    if (step.state != "done" && tap == null) return
    // An app too old for the laptop can do nothing here: no empty bar.
    if (!offer.changes && !step.checked && unpaired == null && problem == null && tap == null) return
    // A new result starts with nothing open, but for a text that was never sent. `doneAt` has whole minutes: a quick
    // rerun has the same one, so a tap that was answered counts too.
    val sent = tap?.takeIf { it.waiting }?.id
    var draft by remember(step.key, step.doneAt, sent) { mutableStateOf(phone.draft(step.key)) }
    var asking by rememberSaveable(step.key, step.doneAt, sent) { mutableStateOf(draft.isNotEmpty()) }
    var empty by remember(step.key) { mutableStateOf(false) }
    if (askNow) {
        LaunchedEffect(step.key) {
            asking = true
            onAsked()
        }
    }
    Column(
        Modifier.fillMaxWidth(),
        Arrangement.spacedBy(8.dp),
    ) {
        val status = tapText(tap) ?: if (step.checked) "Checked" else null
        if (status != null) {
            val color = when {
                tap?.waiting == true -> Ink.yellow
                tap?.result == "refused" -> Ink.orange
                else -> projectColor("g")
            }
            Words(status, color = color, size = 15.sp, bold = true)
        }
        if (problem != null) Words(problem, color = Ink.orange, size = 14.sp)
        if (unpaired != null) {
            Words(unpaired, color = Ink.yellow, size = 14.sp)
            Button("Pair this phone", onClick = phone.openPairing)
        }
        if (offer.changes && asking) {
            TextBox(draft, "What to change", {
                draft = it.take(MOST_TEXT)
                empty = false
                phone.saveDraft(step.key, draft)
            })
            if (empty) Words("Write what to change first.", color = Ink.orange, size = 14.sp)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button("Send changes", Modifier.weight(1f), main = true, color = Ink.orange) {
                    if (draft.isBlank()) {
                        empty = true
                    } else {
                        phone.send("changes", stepFields(step) + ("comment" to draft.trim()))
                    }
                }
                Button("Cancel", Modifier.weight(1f)) { asking = false }
            }
        } else if (offer.changes) {
            if (eachStep && step.checked) {
                AskOnce(
                    button = "Approve step ${step.step}",
                    title = "Approve ${step.project} ${step.step}?",
                    text = "This project approves each step alone. The laptop does it and does not push.",
                    main = true,
                ) { phone.send("approve_step", stepFields(step)) }
            }
            val all = bulk?.named?.takeIf { it.size >= 2 }
            val left = bulk?.left ?: 0
            if (left > 0) {
                val text = if (left == 1) "1 report is not on this phone: it stays unchecked."
                else "$left reports are not on this phone: they stay unchecked."
                Words(text, color = Ink.soft, size = 13.sp)
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (all != null) {
                    Button("Check all ${all.size}", Modifier.weight(1f), main = true, color = Ink.green, mark = "[x]") {
                        phone.check("checked_steps", checkedFields(step.project, all))
                        onChecked()
                    }
                } else if (offer.checked) {
                    Button("Checked", Modifier.weight(1f), main = true, color = Ink.green, mark = "[x]") {
                        phone.check("checked", stepFields(step))
                        onChecked()
                    }
                }
                Button("Ask changes", Modifier.weight(1f), color = Ink.orange, mark = "[~]") { asking = true }
            }
        }
    }
}
