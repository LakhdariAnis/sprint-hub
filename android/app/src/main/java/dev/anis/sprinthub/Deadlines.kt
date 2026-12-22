package dev.anis.sprinthub

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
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
fun DeadlineCard(deadline: Deadline, today: LocalDate) {
    val phone = LocalPhone.current
    val key = deadlineKey(deadline)
    val held = key in phone.held
    val tap = phone.taps.tickOf(deadline)?.takeIf { it.result != "refused" }
    val late = deadline.date < today
    val can = deadline.tick && phone.link == Link.READY && !held && tap == null
    val tick = if (can) {
        Modifier.clip(RoundedCornerShape(14.dp)).clickable(onClickLabel = "Tick", role = Role.Button) { phone.tick(deadline) }
    } else {
        Modifier.semantics(mergeDescendants = true) {}
    }
    Card(tick) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Column(Modifier.weight(1f)) {
                Words(plain(deadline.text), bold = true)
                Words(dueText(deadline.date, today), color = if (late) projectColor("r") else Ink.soft, size = 14.sp)
                when {
                    held -> Words("Ticked, not sent yet", color = Ink.yellow, size = 14.sp)
                    tap?.waiting == true -> Words("Waiting for the laptop", color = Ink.yellow, size = 14.sp)
                    tap != null -> Words("Done on the laptop", color = projectColor("g"), size = 14.sp)
                    !deadline.tick -> Words("Goes when its step is approved", color = Ink.soft, size = 14.sp)
                }
            }
            when {
                held -> Button("Undo", Modifier.width(96.dp), main = true) { phone.undo(key) }
                tap != null -> Chip(if (tap.waiting) "sent" else "done", Ink.soft)
                late -> Chip("late", projectColor("r"))
                else -> Chip("open", Ink.yellow)
            }
        }
    }
}
