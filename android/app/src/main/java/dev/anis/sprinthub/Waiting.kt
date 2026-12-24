package dev.anis.sprinthub

import java.time.OffsetDateTime
import java.time.format.DateTimeParseException

/** One line of what needs Anis. [asks]: Claude waits for him, else there is only something to read. */
data class Waiting(
    val project: String,
    val asks: Boolean,
    val text: String,
    /** Where a tap goes, see [places]. */
    val place: String,
    val since: OffsetDateTime?,
)

/** First what Claude waits for, then what is to read; the oldest first in each. */
fun waiting(projects: List<Project>, taps: List<Tap>, link: Link): List<Waiting> =
    projects.flatMap { waiting(it, taps, link) }
        .sortedWith(compareBy<Waiting> { !it.asks }.thenBy(nullsLast()) { it.since?.toInstant() })

fun waiting(project: Project, taps: List<Tap>, link: Link): List<Waiting> {
    val steps = project.groups.flatMap { it.steps }.associateBy { it.step }
    val home = "$PROJECT:${project.id}"
    fun chat(step: String?) = steps[step]?.let { "$CHAT:${it.key}" } ?: home
    val needs = project.needs.filter {
        when {
            it.kind == "check" -> taps.waitingFor(it.project, it.step, it.sprint) == null
            it.question != null -> taps.answerTo(it.question)?.waiting != true
            else -> true
        }
    }.toMutableList()
    // Per step, the finished ones Anis has not looked at: what the laptop names and what the steps say.
    val read = LinkedHashMap<String, OffsetDateTime?>()
    for (need in needs.filter { it.kind == "check" }) need.step?.let { read[it] = need.since }
    for (step in steps.values.filter { toRead(it, taps) }) read.getOrPut(step.step) { time(step.doneAt) }
    needs.removeAll { it.kind == "check" && it.step != null }

    val lines = mutableListOf<Waiting>()
    // A bulk run is one line: it takes its finished steps with it, and why it stopped.
    for (bulk in project.bulk) {
        val own = bulk.steps.filter { it in read }
        val count = own.size
        val last = own.lastOrNull()
        val stopped = needs.filter { it.kind == "stopped" && it.sprint == bulk.sprint }
        val at = steps[bulk.step]
        if (bulk.state == "stopped" && (stopped.isNotEmpty() || at != null && at.run == null && at.state != "done")) {
            lines += Waiting(
                project.id,
                asks = true,
                "bulk run stopped" + bulk.step?.let { " at $it" }.orEmpty() + if (count > 0) ", $count to read" else "",
                chat(bulk.step),
                stopped.firstOrNull()?.since ?: own.mapNotNull { read[it] }.minOrNull(),
            )
            needs.removeAll(stopped)
        } else if (count > 1) {
            val name = if (bulk.state == "done") "bulk run done, $count steps to read" else "bulk run, $count steps to read"
            val place = steps[last]?.let { "$REPORT:${it.key}" } ?: home
            lines += Waiting(project.id, false, name, place, own.mapNotNull { read[it] }.minOrNull())
        } else {
            continue
        }
        own.forEach(read::remove)
    }
    for (need in needs) {
        val step = need.step?.let { "$it " }.orEmpty()
        val (text, place) = when (need.kind) {
            "question" -> "${step}asks you" to chat(need.step)
            "permission" -> "${step}waits for a permission" to chat(need.step)
            "account" -> "${step}cannot start: ${plain(need.text)}" to chat(need.step)
            "stopped" -> "${step}stopped: ${plain(need.text)}" to chat(need.step)
            "mail" -> leftText(project) to home
            "check" -> "${step}${plain(need.text)}" to home
            else -> "${step}waits for you" to chat(need.step)
        }
        lines += Waiting(project.id, need.kind != "mail" && need.kind != "check", text, place, need.since)
    }
    for ((step, since) in read) {
        val place = steps[step]?.let { "$REPORT:${it.key}" } ?: home
        lines += Waiting(project.id, false, "$step is done, to read", place, since)
    }
    for (group in project.groups) {
        if (approval(project.id, group, taps, link) !is Approval.Offer) continue
        val since = group.steps.mapNotNull { time(it.doneAt) }.maxOrNull()
        lines += Waiting(project.id, false, "sprint ${group.sprint} can be approved", home, since)
    }
    if (taps.any { it.project == project.id && it.result == "refused" && !it.isMessage && it.action != "plan" }) {
        lines += Waiting(project.id, false, "the laptop refused a tap", home, null)
    }
    // A step that asks two things is one line.
    return lines.distinctBy { it.text to it.place }
}

/** Only for the order and the age: a time that cannot be read is no time. */
private fun time(text: String?): OffsetDateTime? = try {
    text?.let(OffsetDateTime::parse)
} catch (_: DateTimeParseException) {
    null
}
