package dev.anis.sprinthub

import java.security.MessageDigest
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

/** One permission question of Claude, from `asks` of a chat file (docs/phone-format.md → Permission questions). */
data class Ask(
    val chat: String,
    val request: String,
    /** The exact text that is shown and hashed. Null: only the laptop can answer, see [laptop]. */
    val call: String?,
    /** `chat` (allow this tool for the whole chat) is offered. */
    val wide: Boolean,
    val why: String?,
    val laptop: String?,
)

fun asks(root: JSONObject): List<Ask> =
    // A file of an older hubd has none.
    (if (root.has("asks")) root.objects("asks") else emptyList()).map {
        Ask(
            chat = it.getString("chat"),
            request = it.getString("request"),
            call = it.orNull("call") { key -> getString(key) },
            wide = it.getBoolean("wide"),
            why = it.orNull("why") { key -> getString(key) },
            laptop = it.orNull("laptop") { key -> getString(key) },
        )
    }

/** Made on the phone from the string it shows: the `hash` of the file is never copied. */
fun callHash(call: String): String =
    MessageDigest.getInstance("SHA-256").digest(call.toByteArray()).joinToString("") { "%02x".format(it) }

fun permissionFields(ask: Ask, call: String, answer: String) =
    linkedMapOf("chat" to ask.chat, "request" to ask.request, "hash" to callHash(call), "answer" to answer)

/** [sign] is `-` or `+` for a line that goes or comes, else a space. */
data class CallLine(val text: String, val sign: Char = ' ')

/** What a `call` says, ready to show: nothing of the input is left out. */
class Call(val tool: String, val folder: String, val lines: List<CallLine>)

/** Null: not a call this phone can show, so it cannot be answered here. */
fun readCall(call: String): Call? = try {
    val root = JSONObject(call)
    val tool = root.getString("tool")
    val input = root.getJSONObject("input")
    val left = input.keys().asSequence().sorted().toMutableList()
    val lines = mutableListOf<CallLine>()
    fun take(key: String): String? = (input.opt(key) as? String)?.also { left.remove(key) }
    fun add(text: String, sign: Char = ' ') =
        visible(text).split('\n').forEach { lines += CallLine(if (sign == ' ') it else "$sign $it", sign) }

    val command = take("command")
    if (command != null) {
        add("$ $command")
    } else {
        (take("file_path") ?: take("notebook_path"))?.let { add(it) }
        take("old_string")?.let { add(it, '-') }
        (take("new_string") ?: take("content"))?.let { add(it, '+') }
    }
    for (key in left) value(key, input.get(key), "").forEach(::add)
    Call(visible(tool), visible(root.getString("folder")), lines)
} catch (_: JSONException) {
    null
}

/** Not `toString()` of the JSON: that writes `/` and new lines as escapes. */
private fun value(name: String, value: Any, indent: String): List<String> = when (value) {
    is JSONObject -> listOf("$indent$name:") +
        value.keys().asSequence().sorted().flatMap { value(it, value.get(it), "$indent  ") }
    is JSONArray -> listOf("$indent$name:") + (0 until value.length()).flatMap { value("-", value.get(it), "$indent  ") }
    else -> {
        val text = value.toString()
        if ('\n' in text) {
            listOf("$indent$name:") + text.split('\n').map { "$indent  $it" }
        } else {
            listOf("$indent$name: $text")
        }
    }
}

/**
 * A character that cannot be seen, or that turns the text around, is written as `\u202e`: what Anis reads is what
 * runs.
 */
fun visible(text: String): String = buildString {
    var at = 0
    while (at < text.length) {
        val code = text.codePointAt(at)
        val next = at + Character.charCount(code)
        val hidden = code != '\n'.code && code != '\t'.code && code != ' '.code &&
            Character.getType(code).toByte() in HIDDEN
        if (hidden) (at until next).forEach { append("\\u%04x".format(text[it].code)) } else append(text, at, next)
        at = next
    }
}

private val HIDDEN = setOf(
    Character.CONTROL, Character.FORMAT, Character.LINE_SEPARATOR, Character.PARAGRAPH_SEPARATOR,
    Character.SPACE_SEPARATOR, Character.PRIVATE_USE, Character.UNASSIGNED, Character.SURROGATE,
)

fun permitTitle(tool: String) = "wants to " + when (tool) {
    "Bash", "PowerShell" -> "run a command"
    "Edit", "MultiEdit", "NotebookEdit" -> "change a file"
    "Write" -> "write a file"
    else -> "use a tool"
} + " ($tool)"

/** The last answer this phone sent to the question. */
fun List<Tap>.answerTo(ask: Ask): Tap? =
    lastOrNull { it.action == "permission" && it.chat == ask.chat && it.request == ask.request }

/** The line over a question that does not wait any more. */
fun goneText(tap: Tap?): String = when {
    tap == null -> "answered on the laptop, or over"
    tap.result == "refused" -> "not taken: ${tap.reason}"
    tap.text == "deny" -> "you said no"
    tap.text == "chat" -> "you allowed it for this chat"
    else -> "you allowed it once"
}
