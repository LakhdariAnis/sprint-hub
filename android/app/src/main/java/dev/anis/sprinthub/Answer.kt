package dev.anis.sprinthub

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/** Where the unsent text of an answer is kept. */
fun answerDraft(project: String, step: String?, question: String?) = "answer:$project/$step/$question"

/** The last answer this phone sent to the question. */
fun List<Tap>.answerTo(question: Question): Tap? = lastOrNull {
    it.action == "answer" && it.project == question.project && it.step == question.step && it.question == question.text
}

/** Refused answers whose question is not on a card any more: they must still be seen. */
fun lostAnswers(taps: List<Tap>, needs: List<Need>): List<Tap> = taps.filter { tap ->
    tap.action == "answer" && tap.result == "refused" &&
        needs.none { it.question != null && taps.answerTo(it.question)?.id == tap.id }
}

/** The buttons of a question and *Write* stand side by side only when each fits on one line. [width] in dp. */
fun sideBySide(options: List<String>, width: Float, fontScale: Float): Boolean {
    val buttons = options.size + 1
    // Beside a button: the page and the panel. In it: its own edge, and "[ " and " ]". A letter is 0.6 of the font.
    val room = (width - 56 - 8 * (buttons - 1)) / buttons - 12
    val letters = (options.map(::plain) + "Write").maxOf { it.length } + 4
    return letters * 14.5f * 0.6f * fontScale <= room
}

fun plain(text: String) = text.replace("`", "")

/** What the phone can do with taps that came back refused: read why, then drop them. */
@Composable
fun Refused(taps: List<Tap>) {
    val phone = LocalPhone.current
    Card {
        for (tap in taps) {
            Words("${refusedWhat(tap)}: ${tap.reason}", color = Ink.orange, size = 15.sp)
        }
        Button("OK") { taps.forEach { phone.dismiss(it.id) } }
    }
}

fun refusedWhat(tap: Tap): String = when (tap.action) {
    "answer" -> "Answer to ${tap.project} ${tap.step} not taken"
    "deadline" -> "“${tap.text}” not ticked"
    "start_step" -> "${tap.step} not started"
    "stop_step" -> "${tap.step} not stopped"
    "done_step" -> "${tap.step} not marked done"
    "start_bulk" -> "Bulk run of ${tap.steps.joinToString()} not started"
    "stop_bulk" -> "Bulk run of sprint ${tap.sprint} not stopped"
    else -> "Plan of ${tap.project} not saved"
}

/** The answers a question names as buttons, the recommended one in colour, and a field for another. */
@Composable
fun AnswerBox(question: Question) {
    val phone = LocalPhone.current
    val tap = phone.taps.answerTo(question)
    // Done and still open: the same question was asked again.
    if (tap?.waiting == true) {
        Words("Waiting for the laptop: ${plain(tap.text.orEmpty())}", color = Ink.yellow, size = 14.sp)
        return
    }
    if (tap?.result == "refused") Words("Refused: ${tap.reason}", color = Ink.orange, size = 14.sp)
    if (phone.link != Link.READY) return
    val kept = answerDraft(question.project, question.step, question.text)
    var draft by remember(kept) { mutableStateOf(phone.draft(kept)) }
    var writing by rememberSaveable(kept) { mutableStateOf(draft.isNotEmpty()) }
    fun send(answer: String) = phone.send(
        "answer",
        linkedMapOf("project" to question.project, "step" to question.step, "question" to question.text, "answer" to answer),
    )
    val options = question.options
    if (options.isNotEmpty() && !writing) {
        @Composable
        fun choice(option: String, modifier: Modifier = Modifier) =
            Button(plain(option), modifier, main = option == question.recommended, asIs = true) { send(option) }
        if (sideBySide(options, LocalWindowInfo.current.containerDpSize.width.value, LocalDensity.current.fontScale)) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                for (option in options) choice(option, Modifier.weight(1f))
                Button("Write", Modifier.weight(1f)) { writing = true }
            }
        } else {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                for (option in options) choice(option)
                Button("Write") { writing = true }
            }
        }
        return
    }
    TextBox(draft, "Your answer", {
        draft = it.take(MOST_TEXT)
        phone.saveDraft(kept, draft)
    })
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        // Nothing to send yet: a tap on it does nothing.
        Button("Send answer", Modifier.weight(1f), main = draft.isNotBlank()) {
            if (draft.isNotBlank()) send(draft.trim())
        }
        if (options.isNotEmpty()) Button("Cancel", Modifier.weight(1f)) { writing = false }
    }
}
