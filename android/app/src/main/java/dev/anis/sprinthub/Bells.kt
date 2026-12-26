package dev.anis.sprinthub

import android.content.SharedPreferences
import androidx.compose.runtime.compositionLocalOf
import androidx.core.content.edit
import java.time.OffsetDateTime

/** What can ring, in the order of the settings. The names are kept on the phone: a new name forgets the switch. */
enum class Kind(val words: String) {
    ASKS("Claude asks"),
    COMMAND("Claude waits for a permission"),
    ANSWER("Claude answered in a chat"),
    STEP_DONE("A step is done"),
    BULK_DONE("A bulk run is done"),
    BULK_STOPPED("A bulk run stopped"),
    ACCOUNT("An account waits"),
    PLAN("Plan tomorrow, in the evening"),
}

/** [muted]: projects as "<project>" and steps as "<project>/<step>". */
data class Bells(val on: Boolean = false, val off: Set<Kind> = setOf(Kind.STEP_DONE), val muted: Set<String> = emptySet()) {
    fun rings(notice: Notice) =
        notice.kind !in off && notice.project !in muted && "${notice.project}/${notice.step}" !in muted

    fun switched(kind: Kind) = copy(off = if (kind in off) off - kind else off + kind)

    fun turned(id: String) = copy(muted = if (id in muted) muted - id else muted + id)

    fun save(to: SharedPreferences) = to.edit {
        putBoolean("on", on)
        putStringSet("off", off.map { it.name }.toSet())
        putStringSet("muted", muted)
        // Turned on again later, what waits by then is not news.
        if (!on) remove(TOLD)
    }

    companion object {
        fun of(prefs: SharedPreferences) = Bells(
            prefs.getBoolean("on", false),
            prefs.getStringSet("off", null)?.let { names -> Kind.entries.filter { it.name in names }.toSet() }
                ?: Bells().off,
            prefs.getStringSet("muted", null)?.toSet().orEmpty(),
        )
    }
}

/** The preferences of [Bells], and in them the keys of what was told already. */
const val BELLS = "bells"
const val TOLD = "told"

/** For the screens. [refused]: Android does not let the app notify. */
class BellSwitch(val bells: Bells = Bells(), val refused: Boolean = false, val change: (Bells) -> Unit = {})

val LocalBells = compositionLocalOf { BellSwitch() }

/** One notification. It names no question and no command: a locked phone can show it to anyone. */
data class Notice(
    val kind: Kind,
    val project: String?,
    /** Null: it is about more than one step. */
    val step: String?,
    /** All the lock screen shows. */
    val title: String,
    val text: String,
    /** What a tap opens, see [places]. */
    val place: String,
    /** The things it stands for: it rings when one of them is new. */
    val keys: Set<String>,
) {
    /** A new thing takes the place of the notification with the same tag. */
    val tag = "$kind/$project/$step" + if (place.startsWith("$TALK:")) "/$place" else ""
}

/** [notices]: what waits now. [keys]: all that is known now, also what needs no notification of its own. */
class News(val notices: List<Notice>, val keys: Set<String>)

private const val EVENING = 20
private const val NIGHT_ENDS = 5
private const val FRESH = 3600L

/** The chat without a step that is on the screen now: its answer is read there and does not ring. */
@Volatile var talkOnScreen: String? = null

/** [told]: the keys of the last time. */
fun news(state: State, taps: List<Tap>, told: Set<String>, now: OffsetDateTime): News {
    val all = state.projects.map { news(it, taps, told) } + talkNews(state, told, now) +
        listOfNotNull(planNews(state, taps, now))
    return News(all.flatMap { it.notices }, all.flatMap { it.keys }.toSet())
}

/**
 * A chat without a step has no line in `needs`. Its title is Anis's first message, so it is not named here.
 *
 * It answered when it works no more and `used_at`, the time of Anis's last message, was not told as answered. The
 * phone may never have seen it work, so a chat it knew, or one written in within the last hour, counts too. An old one
 * that only now is in the list is not news.
 */
private fun talkNews(state: State, told: Set<String>, now: OffsetDateTime): List<News> = state.chats.map { talk ->
    val name = state.projects.find { it.id == talk.project }?.name ?: talk.place ?: talk.folder?.let(::lastName)
    val title = listOfNotNull(name, "chat").joinToString(" ")
    fun notice(kind: Kind, text: String, key: String) =
        Notice(kind, talk.project, null, title, text, "$TALK:${talk.chat}", setOf(key))

    val chat = "${Kind.ANSWER}/$TALK/${talk.firstId}/"
    val at = talk.usedAt?.toInstant()
    when {
        talk.run != null -> {
            val asks = notice(Kind.COMMAND, "Claude waits for a permission", "${Kind.COMMAND}/$TALK/${talk.firstId}")
                .takeIf { talk.run == "asks" }
            News(listOfNotNull(asks), asks?.keys.orEmpty() + "${chat}works/$at")
        }
        talk.error != null || at == null -> News(emptyList(), setOf("${chat}failed/$at"))
        else -> {
            val known = told.any { it.startsWith(chat) } || at.isAfter(now.toInstant().minusSeconds(FRESH))
            val answer = notice(Kind.ANSWER, "Claude answered", "$chat$at").takeIf { known }
            News(listOfNotNull(answer), setOf("$chat$at"))
        }
    }
}

private fun news(project: Project, taps: List<Tap>, told: Set<String>): News {
    val id = project.id
    val steps = project.groups.flatMap { it.steps }.associateBy { it.step }
    val quiet = mutableSetOf<String>()
    val notices = mutableListOf<Notice>()
    fun title(step: String?) = listOfNotNull(project.name, step).joinToString(" ")
    fun chat(step: String?) = steps[step]?.let { "$CHAT:${it.key}" } ?: "$PROJECT:$id"

    // `since` starts anew when hubd does, so only a command has it: nothing else tells two of them apart.
    val asks = project.needs.mapNotNull { need ->
        val (kind, thing) = when {
            need.question != null && taps.answerTo(need.question)?.waiting == true -> return@mapNotNull null
            need.kind == "question" || need.kind == "needs you" -> Kind.ASKS to need.text
            need.kind == "permission" -> Kind.COMMAND to need.since.toInstant()
            need.kind == "account" -> Kind.ACCOUNT to ""
            need.kind == "stopped" -> Kind.BULK_STOPPED to ""
            else -> return@mapNotNull null
        }
        Triple(kind, need.step, "$kind/$id/${need.step}/$thing")
    }.toMutableList()
    for (bulk in project.bulk.filter { it.state == "stopped" }) {
        // The last run of a sprint stays in the file: this one is over when the step went on without it.
        val at = steps[bulk.step]?.takeIf { it.run == null && it.state != "done" } ?: continue
        asks += Triple(Kind.BULK_STOPPED, at.step, "${Kind.BULK_STOPPED}/$id/${at.step}/")
    }
    for ((of, same) in asks.groupBy({ it.first to it.second }, { it.third })) {
        val (kind, step) = of
        val text = when (kind) {
            Kind.COMMAND -> "Claude waits for a permission"
            Kind.ACCOUNT -> "Cannot start: the Claude account waits for you"
            Kind.BULK_STOPPED -> "The run stopped"
            else -> "Claude asks you"
        }
        notices += Notice(kind, id, step, title(step), text, chat(step), same.toSet())
    }

    // A run tells its end, not each step. One that runs again after that end is told by itself.
    val covered = mutableSetOf<String>()
    for (bulk in project.bulk) {
        if (bulk.state != "done") {
            val stop = "${Kind.BULK_STOPPED}/$id/${bulk.step}/"
            val new = stop !in told && notices.any { stop in it.keys }
            if (bulk.state == "running" || new) covered += bulk.steps
            continue
        }
        val key = "${Kind.BULK_DONE}/$id/${bulk.sprint}/${bulk.steps}"
        quiet += key
        if (key !in told) covered += bulk.steps
        val ran = bulk.steps.mapNotNull { steps[it] }.filter { it.state == "done" }
        val count = ran.count { toRead(it, taps) }
        if (count == 0) continue
        val name = listOfNotNull(project.name, "sprint ${bulk.sprint}").joinToString(" ")
        val text = "Bulk run done, ${count(count, "step")} to read"
        notices += Notice(Kind.BULK_DONE, id, null, name, text, "$REPORT:${ran.last().key}", setOf(key))
    }
    for (step in steps.values) {
        // One Anis did himself has no time.
        if (step.doneAt == null || !toRead(step, taps)) continue
        val key = "${Kind.STEP_DONE}/${step.key}/${step.doneAt}"
        quiet += key
        if (step.step in covered) continue
        notices += Notice(Kind.STEP_DONE, id, step.step, title(step.step), "Done, to read", "$REPORT:${step.key}", setOf(key))
    }
    return News(notices, quiet + notices.flatMap { it.keys })
}

/** From the evening until the night ends, while the coming day has no project. */
private fun planNews(state: State, taps: List<Tap>, now: OffsetDateTime): News? {
    val day = when {
        now.hour >= EVENING -> now.toLocalDate().plusDays(1)
        now.hour < NIGHT_ENDS -> now.toLocalDate()
        else -> return null
    }
    val planned = state.plan.any { it.date == day && it.lanes.isNotEmpty() } ||
        taps.any { it.action == "plan" && it.waiting && it.goal != null && it.date == day.toString() }
    if (planned) return null
    val notice = Notice(Kind.PLAN, null, null, "Plan tomorrow", "No project is chosen yet", DAY, setOf("${Kind.PLAN}/$day"))
    return News(listOf(notice), notice.keys)
}

/** The next time [planNews] can have something to say. */
fun nextEvening(now: OffsetDateTime): OffsetDateTime =
    now.toLocalDate().atTime(EVENING, 0).atOffset(now.offset).let { if (it.isAfter(now)) it else it.plusDays(1) }

/** [post] rings now. [stay]: the tags that may still stand there. [told]: to keep for the next time. */
class Ring(val post: List<Notice>, val stay: Set<String>, val told: Set<String>)

/**
 * [told] null: the notifications were just turned on, and what waits is on the screen in front of him. What is muted
 * counts as told, so nothing old rings when it is not muted any more. What is gone is forgotten: it can come again.
 */
fun ring(state: State, taps: List<Tap>, bells: Bells, told: Set<String>?, now: OffsetDateTime, open: String? = null): Ring {
    val news = news(state, taps.acked(state.acks), told.orEmpty(), now)
    val loud = news.notices.filter { bells.rings(it) && !(it.kind == Kind.ANSWER && it.place == "$TALK:$open") }
    return Ring(
        if (told == null) emptyList() else loud.filter { notice -> notice.keys.any { it !in told } },
        loud.map { it.tag }.toSet(),
        news.keys,
    )
}

/**
 * With what the laptop says about them now. The outbox takes the acks in only while the app is open: without this a
 * step sent back from the phone, or an answer the laptop refused, would never ring.
 */
fun List<Tap>.acked(acks: Map<String, Ack>): List<Tap> = map { tap ->
    val ack = acks[tap.id]
    if (ack == null || !tap.waiting) tap else tap.copy(result = ack.result, reason = ack.reason)
}

/** Whether a notification's [place] can be opened: anyone can send the app one. */
fun canOpen(place: String, projects: List<Project>, chats: List<Talk> = emptyList()): Boolean =
    place == DAY || place == LIST || chats.any { chat -> chat.ids.any { place == "$TALK:$it" } } ||
    place.substringBefore(':') in setOf(PROJECT, CHAT, REPORT) &&
    projects.any { it.id == place.substringAfter(':', "").substringBefore('/') }

/** From a notification: back goes to the project it is about. */
fun List<String>.goFromBell(place: String): List<String> =
    // A chat without a step can have no project: back goes to the list, which has it.
    if (place.startsWith("$TALK:")) goTo(LIST).goTo(place) else if (place == DAY || place == LIST) goTo(place) else goTo("$PROJECT:${place.substringAfter(':').substringBefore('/')}").goTo(place)
