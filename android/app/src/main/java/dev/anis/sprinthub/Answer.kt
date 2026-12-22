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

/** The buttons of a question stand side by side only when they are short. */
fun sideBySide(options: List<String>) = options.size <= 3 && options.all { plain(it).length <= 9 }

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
    else -> "Plan of ${tap.project} not saved"
}

/** The answers a question names as buttons, the recommended one in colour, and a field for another. */
@Composable
fun AnswerBox(question: Question) {
    val phone = LocalPhone.current
    val tap = phone.taps.answerTo(question)
    if (tap != null && tap.result != "refused") {
        val said = plain(tap.text.orEmpty())
        if (tap.waiting) {
            Words("Waiting for the laptop: $said", color = Ink.yellow, size = 14.sp)
        } else {
            Words("Answered on the laptop: $said", color = projectColor("g"), size = 14.sp)
        }
        return
    }
    tap?.let { Words("Refused: ${it.reason}", color = Ink.orange, size = 14.sp) }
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
            Button(plain(option), modifier, main = option == question.recommended) { send(option) }
        if (sideBySide(options)) {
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
