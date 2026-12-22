package dev.anis.sprinthub

import java.io.File
import java.io.IOException
import java.time.OffsetDateTime
import java.time.format.DateTimeParseException
import org.json.JSONException
import org.json.JSONObject

/** The chat of one step, `phone/chats/<project>/<step>.json` (docs/phone-format.md). */
class Chat(val readable: Boolean, val cut: Boolean, val messages: List<Said>)

/** [from] is `claude`, `me` or `work`. [action] is the tap it came from, when the phone sent it. */
data class Said(val from: String, val at: OffsetDateTime?, val text: String, val action: String?)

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
                )
            },
        )
    }
} catch (_: JSONException) {
    null
} catch (_: DateTimeParseException) {
    null
}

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
