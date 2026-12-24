package dev.anis.sprinthub

import java.io.File
import java.io.IOException
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.DateTimeParseException
import java.util.Locale
import org.json.JSONException
import org.json.JSONObject

/** The chat of one step, `phone/chats/<project>/<step>.json` (docs/phone-format.md). */
class Chat(
    val readable: Boolean,
    val cut: Boolean,
    val messages: List<Said>,
    /** Why it is not [readable], in the laptop's words. New in 0.9.0. */
    val why: String? = null,
    /** The permission questions that wait, oldest first. */
    val asks: List<Ask> = emptyList(),
)

/**
 * [from] is `claude`, `me` or `work`. [action] is the tap it came from, when the phone sent it. [pictures]: how many
 * came with it.
 */
data class Said(val from: String, val at: OffsetDateTime?, val text: String, val action: String?, val pictures: Int = 0)

/** Null: not a chat this app can read. A newer `version` is not read, as for the state. */
fun parseChat(text: String): Chat? = try {
    val root = JSONObject(text)
    if (root.getInt("version") > VERSION) {
        null
    } else {
        Chat(
            readable = root.getBoolean("readable"),
            cut = root.getBoolean("cut"),
            messages = root.objects("messages").map {
                Said(
                    from = it.getString("from"),
                    at = it.orNull("at") { key -> OffsetDateTime.parse(getString(key)) },
                    text = it.getString("text"),
                    action = it.orNull("action") { key -> getString(key) },
                    pictures = it.optInt("pictures"), // an older laptop does not say
                )
            },
            why = if (root.isNull("why")) null else root.getString("why"),
            asks = asks(root),
        )
    }
} catch (_: JSONException) {
    null
} catch (_: DateTimeParseException) {
    null
}

/** The messages of this phone that the chat file does not show yet, in the order they were written. */
fun ownMessages(chat: Chat?, taps: List<Tap>, step: String): List<Tap> {
    val shown = chat?.messages?.mapNotNull { it.action }?.toSet().orEmpty()
    return taps.filter { it.isMessage && "${it.project}/${it.step}" == step && it.id !in shown }.sortedBy { it.id }
}

/** The line under a message of this phone. */
fun messageState(tap: Tap, now: OffsetDateTime, zone: ZoneId): String = when (tap.result) {
    null -> when (tap.pictures) {
        0 -> "Waiting for the laptop"
        1 -> "The picture goes to the laptop"
        else -> "The pictures go to the laptop"
    }
    "waiting" -> listOfNotNull("The laptop has it", tap.reason?.replaceFirstChar { it.uppercase() }).joinToString(". ")
    "done" -> gotText(tap.ackAt, now, zone)
    else -> "Not sent: ${tap.reason}"
}

/** "Claude got it, 14:32", with the day when it was not today. */
fun gotText(at: OffsetDateTime?, now: OffsetDateTime, zone: ZoneId): String {
    if (at == null) return "Claude got it"
    return "Claude got it, ${atText(at, now, zone)}"
}

/** "14:32", with the day when it was not today. */
fun atText(at: OffsetDateTime, now: OffsetDateTime, zone: ZoneId): String {
    val then = at.atZoneSameInstant(zone)
    val today = then.toLocalDate() == now.atZoneSameInstant(zone).toLocalDate()
    return (if (today) TIME else DAY_TIME).format(then)
}

private val TIME = DateTimeFormatter.ofPattern("HH:mm")
private val DAY_TIME = DateTimeFormatter.ofPattern("d MMM, HH:mm", Locale.US)

/** Where a step's chat is, or null when an id is not a plain folder name. */
fun chatFile(vault: File, project: String, step: String): File? {
    if (listOf(project, step).any { it in setOf("", ".", "..") || '/' in it }) return null
    return File(vault, "phone/chats/$project/$step.json")
}

/** hubd writes 100 KB at most. */
private const val MOST_BYTES = 400_000

/** Not on the main thread. A link that leads out of its folder is not read. */
fun loadChat(file: File): Chat? = try {
    file.takeIf { it.isFile && it.length() <= MOST_BYTES }
        ?.let { inFolder(file.parentFile!!, file.name) }
        ?.let { parseChat(it.readText()) }
} catch (_: IOException) {
    null
}
