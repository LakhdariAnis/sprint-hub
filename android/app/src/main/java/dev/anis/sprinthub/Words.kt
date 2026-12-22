package dev.anis.sprinthub

import java.time.Duration
import java.time.OffsetDateTime

/** hubd writes the state every 5 minutes, also when nothing changed. Two missed ones: the laptop is off or away. */
val OLD: Duration = Duration.ofMinutes(10)

fun isOld(writtenAt: OffsetDateTime, now: OffsetDateTime): Boolean = Duration.between(writtenAt, now) >= OLD

fun seenText(writtenAt: OffsetDateTime, now: OffsetDateTime): String {
    val ago = Duration.between(writtenAt, now)
    return when {
        isOld(writtenAt, now) -> "Laptop not seen for ${span(ago)}, this can be old"
        ago.toMinutes() < 1 -> "Laptop seen just now" // also when its clock is a bit ahead
        else -> "Laptop seen ${span(ago)} ago"
    }
}

private fun span(time: Duration): String = when {
    time.toHours() < 1 -> "${time.toMinutes()} min"
    time.toDays() < 1 -> "${time.toHours()} h"
    else -> count(time.toDays().toInt(), "day")
}

private fun count(n: Int, thing: String) = if (n == 1) "1 $thing" else "$n ${thing}s"

/** The line under a project's name. */
fun leftText(project: Project): String {
    project.mails?.let {
        return when {
            it.check > 0 -> "${count(it.check, "mail")} to check"
            it.send > 0 -> "${count(it.send, "mail")} to send"
            it.reply > 0 -> "${count(it.reply, "mail")} to answer"
            else -> "No mails wait"
        }
    }
    val hours = project.hoursLeft?.let { "${if (it % 1 == 0.0) it.toInt().toString() else it.toString()} h left" }
    return listOfNotNull(project.sprint?.let { "sprint $it" }, hours).joinToString(", ").ifEmpty { "No sprint now" }
}

fun troubleText(trouble: Trouble, folder: String): String = when (trouble) {
    Trouble.NO_FOLDER -> "The folder $folder is not on this phone. Check Syncthing, or choose another folder."
    Trouble.NO_FILE -> "There is no phone/state.json in $folder yet. The laptop writes it, then Syncthing brings it here."
    Trouble.BROKEN -> "The file from the laptop cannot be read. The next one the laptop writes will replace it."
    Trouble.NEWER -> "The laptop has a newer Sprint Hub than this phone. Update this app."
}
