package dev.anis.sprinthub

import androidx.compose.runtime.Composable
import java.time.Duration
import java.time.OffsetDateTime

/** The laptop's row: what is known of it, and what this phone can do. */
fun laptopRow(link: Link, writtenAt: OffsetDateTime?, now: OffsetDateTime): Pair<String, String> {
    val seen = when {
        writtenAt == null -> "Not seen yet"
        isOld(writtenAt, now) -> "Not seen for ${span(Duration.between(writtenAt, now))}"
        Duration.between(writtenAt, now).toMinutes() < 1 -> "Seen just now"
        else -> "Seen ${span(Duration.between(writtenAt, now))} ago"
    }
    return when (link) {
        Link.OTHER_KEY -> "Has a new code" to "only reads"
        Link.LAPTOP_UNPAIRED -> "$seen, not paired there" to "only reads"
        Link.UNPAIRED -> seen to "not paired"
        Link.NOTHING_TO_ANSWER -> seen to "only reads"
        Link.READY -> seen to if (writtenAt != null && isOld(writtenAt, now)) "waits" else "paired"
    }
}

@Composable
fun SettingsPage(
    seen: Seen,
    now: OffsetDateTime,
    folder: String,
    pickProblem: Boolean,
    onPick: () -> Unit,
    follow: Boolean,
    onFollow: (Boolean) -> Unit,
) {
    val phone = LocalPhone.current
    Screen(seen, folder) {
        heading("Laptop")
        item(key = "laptop") {
            val (title, end) = laptopRow(phone.link, seen.state?.writtenAt, now)
            val color = when (end) {
                "paired" -> Ink.green
                "waits" -> Ink.orange
                "only reads" -> Ink.red
                else -> Ink.yellow
            }
            Rows {
                ItemRow(title, end = end, endColor = color, last = phone.link != Link.READY)
                // Not paired yet: the card on top has the button.
                if (phone.link == Link.READY) ItemRow("Pair again", end = ">", last = true, onClick = phone.openPairing)
            }
        }
        item(key = "folder") { Folder(folder, pickProblem, onPick) }
        heading("Look")
        item(key = "look") { Rows { ItemRow("Colours follow the PC", last = true, on = follow) { onFollow(!follow) } } }
    }
}
