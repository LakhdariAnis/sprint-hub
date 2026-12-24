package dev.anis.sprinthub

import androidx.compose.runtime.Composable
import java.time.LocalDate
import java.time.temporal.ChronoUnit

fun deadlineKey(deadline: Deadline) = "${deadline.date}/${deadline.text}"

fun deadlineFields(deadline: Deadline): Map<String, Any?> =
    linkedMapOf("date" to deadline.date.toString(), "text" to deadline.text)

fun dueText(date: LocalDate, today: LocalDate): String = when (val days = ChronoUnit.DAYS.between(today, date)) {
    0L -> "today"
    1L -> "tomorrow"
    -1L -> "1 day late"
    else -> if (days < 0) "${-days} days late" else "in $days days"
}

/** The last tick this phone sent for it. */
fun List<Tap>.tickOf(deadline: Deadline): Tap? = lastOrNull {
    it.action == "deadline" && it.date == deadline.date.toString() && it.text == deadline.text
}

/** A tap ticks it; for a few seconds Undo takes that back and nothing is sent. */
@Composable
fun DeadlineRow(deadline: Deadline, today: LocalDate, last: Boolean) {
    val phone = LocalPhone.current
    val held = deadlineKey(deadline) in phone.held
    // Done and still listed: it was added again.
    val waiting = phone.taps.tickOf(deadline)?.waiting == true
    val days = ChronoUnit.DAYS.between(today, deadline.date)
    val can = deadline.tick && phone.link == Link.READY && !held && !waiting
    ItemRow(
        plain(deadline.text),
        number = if (held || waiting) "[x]" else "[ ]",
        end = dueText(deadline.date, today),
        endColor = when {
            days < 0 -> projectColor("r")
            days <= 3 -> Ink.yellow
            else -> Ink.soft
        },
        under = when {
            held -> "ticked, not sent yet"
            waiting -> "waits for the laptop"
            !deadline.tick -> "goes when its step is approved"
            else -> null
        },
        underColor = if (held || waiting) Ink.yellow else Ink.soft,
        last = last,
        onClick = if (can) ({ phone.tick(deadline) }) else null,
    )
}
