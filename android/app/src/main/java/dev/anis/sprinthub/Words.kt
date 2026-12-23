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
    val hours = project.hoursLeft?.let(::hoursText)
    return listOfNotNull(project.sprint?.let { "sprint $it" }, hours).joinToString(", ").ifEmpty { "No sprint now" }
}

fun hoursText(hours: Double) = "${if (hours % 1 == 0.0) hours.toInt().toString() else hours.toString()} h left"

fun troubleText(trouble: Trouble, folder: String): String = when (trouble) {
    Trouble.NO_FOLDER -> "The folder $folder is not on this phone. Check Syncthing, or choose another folder."
    Trouble.NO_FILE -> "There is no phone/state.json in $folder yet. The laptop writes it, then Syncthing brings it here."
    Trouble.BROKEN -> "The file from the laptop cannot be read. The next one the laptop writes will replace it."
    Trouble.NEWER -> "The laptop has a newer Sprint Hub than this phone. Update this app."
}

fun agoText(since: OffsetDateTime, now: OffsetDateTime): String {
    val ago = Duration.between(since, now)
    return if (ago.toMinutes() < 1) "just now" else "${span(ago)} ago"
}

fun needTitle(need: Need, name: String): String {
    val what = need.step ?: need.sprint?.let { "sprint $it" }
    val who = listOfNotNull(name, what).joinToString(" ")
    return when (need.kind) {
        "question" -> "$who asks"
        "check" -> "$who is done"
        "permission" -> "$who waits for a permission"
        "stopped" -> "$who stopped"
        "mail" -> "$name mails"
        else -> who
    }
}

fun needText(need: Need): String = when (need.kind) {
    "check" -> need.report?.let(::reportText) ?: "No report"
    "permission" -> "${need.text}. It waits at the laptop: answer it there."
    // Questions are written in markdown.
    else -> need.text.replace("`", "")
}

private fun reportText(report: Report): String = listOfNotNull(
    "Report ready",
    report.pictures.takeIf { it > 0 }?.let { count(it, "picture") },
    report.videos.takeIf { it > 0 }?.let { count(it, "video") },
).joinToString(", ")

fun runChip(run: String): String = when (run) {
    "gone" -> "terminal closed"
    else -> run
}

/** The line of a step that runs: "12 min, checklist 2 of 3". */
fun runningText(step: Step, now: OffsetDateTime): String = listOfNotNull(
    step.startedAt?.let { span(Duration.between(it, now).coerceAtLeast(Duration.ZERO)) },
    step.sprint?.let { "sprint $it" },
    if (step.tasks > 0) "checklist ${step.tasksDone} of ${step.tasks}" else null,
).joinToString(", ")

/** Under the title of a report: "demo, sprint 1, took 24 min". */
fun reportLine(step: Step, project: String?): String = listOfNotNull(
    project ?: step.project,
    step.sprint?.let { "sprint $it" },
    step.minutes?.let { "took $it min" },
).joinToString(", ")

/** The line under a step in its project. */
fun stepText(step: Step): String {
    step.run?.let { run ->
        val tasks = if (step.tasks > 0) ", checklist ${step.tasksDone} of ${step.tasks}" else ""
        return runChip(run) + tasks
    }
    return when (step.state) {
        "done" -> when {
            step.checked -> "done, checked"
            step.report != null -> "done, to read"
            else -> "done"
        }
        "changes" -> "changes asked"
        "todo" -> step.blocked?.let { "to do, $it" } ?: "to do"
        else -> step.state
    }
}

fun groupTitle(group: Group): String = when {
    group.sprint == null -> "No sprint"
    group.parallel -> "Sprint ${group.sprint}, parallel"
    else -> "Sprint ${group.sprint}"
}

fun groupText(group: Group): String? =
    group.total?.let { "${group.done} of ${count(it, "step")} done, ${group.checked} checked" }

/** At the end of the row of a step. */
fun rowEnd(step: Step, taps: List<Tap>): String? = when (val mark = markOf(step)) {
    Mark.CHECKED, Mark.READ, Mark.CHANGES ->
        if (taps.waitingFor(step.project, step.step, step.sprint) != null) "sent" else mark.words.takeIf { mark != Mark.CHANGES }
    Mark.ASKS -> mark.words
    Mark.RUNS -> if (step.tasks > 0) "${step.tasksDone} of ${step.tasks}" else mark.words
    Mark.GONE, Mark.WAITS -> null
}

/** Under the title of the row: what is too long for its end. */
fun rowUnder(step: Step): String? = when (val mark = markOf(step)) {
    Mark.GONE, Mark.CHANGES -> mark.words
    Mark.WAITS -> step.blocked
    else -> null
}

/** Under the title of a chat: "Running, checklist 2 of 3". */
fun chatTopLine(step: Step): String = stepText(step).replaceFirstChar { it.uppercase() }
