package dev.anis.sprinthub

import java.time.OffsetDateTime
import org.json.JSONException
import org.json.JSONObject

/** What the app shows of `phone/state.json`. The format is in docs/phone-format.md. */
class State(val writtenAt: OffsetDateTime, val projects: List<Project>)

class Project(
    val id: String,
    val name: String,
    val short: String,
    val color: String,
    val state: String,
    val sprint: Int?,
    val hoursLeft: Double?,
    val mails: Mails?,
    /** How much of the current sprint is finished, 0 to 1. Null: it has no step left, or there is no sprint. */
    val done: Float?,
)

class Mails(val check: Int, val send: Int, val reply: Int)

enum class Trouble { NO_FOLDER, NO_FILE, BROKEN, NEWER }

class TroubleException(val trouble: Trouble) : Exception(trouble.name)

const val VERSION = 1

/** Throws [TroubleException] when the text is not a state this app can read. */
fun parseState(text: String): State = try {
    val root = JSONObject(text)
    // First, because in a newer version every other field can be different.
    if (root.getInt("version") > VERSION) throw TroubleException(Trouble.NEWER)
    val done = root.objects("sprints").associate {
        val total = it.getInt("total")
        (it.getString("project") to it.getInt("sprint")) to
            (if (total > 0) it.getInt("done").toFloat() / total else null)
    }
    State(
        writtenAt = OffsetDateTime.parse(root.getString("written_at")),
        projects = root.objects("projects").map {
            val id = it.getString("id")
            val sprint = it.orNull("sprint") { key -> getInt(key) }
            Project(
                id = id,
                name = it.getString("name"),
                short = it.getString("short"),
                color = it.getString("color"),
                state = it.getString("state"),
                sprint = sprint,
                hoursLeft = it.orNull("hours_left") { key -> getDouble(key) },
                mails = it.orNull("mails") { key -> getJSONObject(key) }
                    ?.let { m -> Mails(m.getInt("check"), m.getInt("send"), m.getInt("reply")) },
                done = sprint?.let { number -> done[id to number] },
            )
        },
    )
} catch (e: JSONException) {
    throw TroubleException(Trouble.BROKEN)
} catch (e: java.time.format.DateTimeParseException) {
    throw TroubleException(Trouble.BROKEN)
}

private fun JSONObject.objects(key: String): List<JSONObject> =
    getJSONArray(key).let { list -> List(list.length()) { list.getJSONObject(it) } }

/** A field is always there, so a missing one is a broken file and not a null. */
private fun <T> JSONObject.orNull(key: String, read: JSONObject.(String) -> T): T? {
    if (!has(key)) throw JSONException("no $key")
    return if (isNull(key)) null else read(key)
}
