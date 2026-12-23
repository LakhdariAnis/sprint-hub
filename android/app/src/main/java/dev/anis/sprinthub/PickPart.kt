package dev.anis.sprinthub

import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.text.selection.DisableSelection
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.io.File

private const val NEITHER = "neither"

/** The message a pick sends to the step's chat; [name] null: none of them. */
fun pickText(name: String?): String =
    if (name == null) {
        "About the options in your report: I want neither of them."
    } else {
        "About the options in your report: I pick \"$name\"."
    }

/** Under which name the pick of a step is kept. */
fun pickKey(step: Step): String = "pick:${step.key}"

/** What is kept: the result it was picked on, then the name. */
fun keptPick(step: Step, name: String?): String = "${step.doneAt}\n${name ?: NEITHER}"

/**
 * The pick that still stands; null: he can pick. It stands while the step runs again, and on the result it was made
 * on, unless the laptop refused it.
 */
fun picked(step: Step, kept: String, taps: List<Tap>): String? {
    if ('\n' !in kept) return null
    val name = kept.substringAfter('\n')
    if (step.state == "done" && kept.substringBefore('\n') != step.doneAt.toString()) return null
    val text = pickText(name.takeIf { it != NEITHER })
    val tap = taps.lastOrNull { it.isMessage && "${it.project}/${it.step}" == step.key && it.text == text }
    return name.takeIf { tap?.result != "refused" }
}

/** The designs side by side, two in a row, and the buttons that send the pick. */
@Composable
fun PickPart(options: List<Option>, folder: File, change: Int, step: Step?, onZoom: (String) -> Unit) = DisableSelection {
    val phone = LocalPhone.current
    val open = step != null && step.state != "todo" && phone.link == Link.READY
    var kept by remember(step?.key) { mutableStateOf(step?.let { phone.draft(pickKey(it)) }.orEmpty()) }
    val done = step?.let { picked(it, kept, phone.taps) }
    var chosen by rememberSaveable(step?.key, step?.doneAt) { mutableStateOf<String?>(null) }
    var missing by remember { mutableStateOf(false) }
    var sending by remember { mutableStateOf(false) }

    fun send(name: String?) {
        val at = step ?: return
        if (sending) return
        sending = true
        phone.say(at.project, at.step, pickText(name)) { written ->
            sending = false
            if (written) {
                kept = keptPick(at, name)
                phone.saveDraft(pickKey(at), kept)
            }
        }
    }

    AskPanel("? pick one", if (done == null) "Which one?" else if (done == NEITHER) "You picked neither." else "You picked $done.") {
        for (row in options.chunked(2)) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                for (option in row) {
                    val on = (done ?: chosen) == option.name
                    Column(
                        Modifier.weight(1f).border(2.dp, if (on) Ink.yellow else Ink.line, Corner).padding(6.dp),
                        Arrangement.spacedBy(6.dp),
                    ) {
                        Picture(folder, Block.Picture("", option.picture), change) { onZoom(option.picture) }
                        Column(
                            Modifier.fillMaxWidth().heightIn(min = 48.dp).selectable(on, open && done == null, Role.RadioButton) {
                                chosen = option.name
                                missing = false
                            },
                            Arrangement.spacedBy(4.dp),
                        ) {
                            Words("${if (on) "(o)" else "( )"} ${option.name}", size = 14.sp, bold = on, mono = true)
                            if (option.line.isNotEmpty()) {
                                Words(option.line.joinToString("") { it.text }, color = Ink.soft, size = 14.sp)
                            }
                        }
                    }
                }
                // An odd last one keeps the width of the others.
                if (row.size == 1) Column(Modifier.weight(1f)) {}
            }
        }
        if (open && done == null) {
            phone.problem?.let { Words(it, color = Ink.orange, size = 14.sp) }
            if (missing) Words("Tap one of them first.", color = Ink.orange, size = 14.sp)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button("Send pick", Modifier.weight(1f), main = true) {
                    val name = chosen?.takeIf { name -> options.any { it.name == name } }
                    if (name == null) missing = true else send(name)
                }
                Button("Neither", Modifier.weight(1f)) { send(null) }
            }
            if (step != null && step.state == "done") {
                Words("A message makes this finished step run again.", color = Ink.soft, size = 13.sp)
            }
        }
    }
}
