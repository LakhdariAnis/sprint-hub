package dev.anis.sprinthub

import java.io.File
import java.io.IOException
import java.security.MessageDigest
import java.security.SecureRandom
import java.time.Duration
import java.time.LocalDateTime
import java.time.OffsetDateTime
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.time.format.DateTimeParseException
import java.time.temporal.ChronoUnit
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec
import org.json.JSONException
import org.json.JSONObject

/** The taps Anis sends to the laptop, as docs/phone-format.md says under `inbox/<id>.json`. */

private const val ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
private const val CODE_LENGTH = 20

/** The key in the code Anis typed, or null when it cannot be a code of `hubd phone pair`. */
fun keyFromCode(typed: String): String? {
    val key = typed.uppercase()
        .filterNot { it == '-' || it.isWhitespace() }
        .replace('O', '0')
        .replace('I', '1')
        .replace('L', '1')
    return key.takeIf { it.length == CODE_LENGTH && it.all(ALPHABET::contains) }
}

fun sign(key: String, text: String): String {
    val mac = Mac.getInstance("HmacSHA256")
    mac.init(SecretKeySpec(key.toByteArray(), "HmacSHA256"))
    return mac.doFinal(text.toByteArray()).hex()
}

private fun ByteArray.hex() = joinToString("") { "%02x".format(it) }

/** What `state.json` says in `key_check` when the laptop holds the same key. */
fun keyCheck(key: String): String = sign(key, "key").take(8)

/**
 * A JSON string. Written here, not by `org.json`: Android's and the tests' escape `/` differently, and the signature is
 * over the exact text. [slash] writes `\/`, as Android does.
 */
private fun quoted(text: String, slash: Boolean): String = buildString {
    append('"')
    for (c in text) {
        when (c) {
            '"', '\\' -> append('\\').append(c)
            '/' -> append(if (slash) "\\/" else "/")
            '\n' -> append("\\n")
            '\r' -> append("\\r")
            '\t' -> append("\\t")
            '\b' -> append("\\b")
            '\u000c' -> append("\\f")
            else -> if (c < ' ') append("\\u%04x".format(c.code)) else append(c)
        }
    }
    append('"')
}

private fun json(value: Any?): String = when (value) {
    null -> "null"
    is String -> quoted(value, slash = true)
    is List<*> -> value.joinToString(",", "[", "]") { json(it) }
    is Map<*, *> -> value.entries.joinToString(",", "{", "}") { "${json(it.key)}:${json(it.value)}" }
    else -> value.toString()
}

/** The signed text. The [fields] of the action stay in the order given. */
fun payload(id: String, madeAt: String, action: String, fields: Map<String, Any?>): String =
    json(linkedMapOf<String, Any?>("version" to VERSION, "id" to id, "made_at" to madeAt, "action" to action) + fields)

fun inboxText(payload: String, sig: String): String =
    "{\n  \"payload\": ${quoted(payload, slash = false)},\n  \"sig\": \"$sig\"\n}\n"

private val ID_TIME = DateTimeFormatter.ofPattern("yyyyMMdd'T'HHmmss'Z'")

fun tapId(at: OffsetDateTime, random: Int = SecureRandom().nextInt()): String =
    "${at.withOffsetSameInstant(ZoneOffset.UTC).format(ID_TIME)}-%08x".format(random)

private fun timeOf(id: String): OffsetDateTime? = try {
    LocalDateTime.parse(id.substringBefore('-'), ID_TIME).atOffset(ZoneOffset.UTC)
} catch (_: DateTimeParseException) {
    null
}

/** One tap and what became of it. [result] is null while it waits for the laptop. */
data class Tap(
    val id: String,
    val action: String,
    val project: String,
    val step: String?,
    val sprint: Int?,
    val madeAt: OffsetDateTime,
    val result: String? = null,
    val reason: String? = null,
    val resolvedAt: OffsetDateTime? = null,
    /** What a `message` or an `answer` says, the text of a ticked deadline, or the choice of a `profile`. */
    val text: String? = null,
    /** When the laptop said [result]. */
    val ackAt: OffsetDateTime? = null,
    /** The question an `answer` answers. */
    val question: String? = null,
    /** Of a `plan` or a `deadline`, as sent. */
    val date: String? = null,
    val mode: String? = null,
    val goal: String? = null,
    /** The steps a `checked_steps` or a `start_bulk` names. */
    val steps: List<String> = emptyList(),
    /** The chat without a step that a `chat_message`, `stop_chat` or `chat_model` is for. */
    val chat: String? = null,
    /** Of a `new_chat`: the general folder. Of it and a `chat_model`: what was chosen. */
    val place: String? = null,
    /** Of a `new_chat`: any other folder. */
    val folder: String? = null,
    val model: String? = null,
    val effort: String? = null,
    /** Of a `new_project`. */
    val name: String? = null,
    /** Of a `permission`: the question it answers. */
    val request: String? = null,
    /** How many pictures a message has. */
    val pictures: Int = 0,
    /** Of a `screen_on`: the app to open, or how to show the screen. */
    val app: String? = null,
    val show: String? = null,
    /** Of a `move_chat` or a `project_account`: the Claude account. */
    val account: String? = null,
) {
    /** It decides about a step or a sprint. */
    val decides get() = action in DECISIONS

    /** What it is about: a new tap replaces what was said about an older one. */
    val target get() = when (action) {
        "answer" -> "answer/$project/$step/$question"
        "deadline" -> "deadline/$date/$text"
        "plan" -> "plan/$date/$project"
        "checked_steps" -> "steps/$project/${steps.sorted()}"
        "profile" -> "profile"
        "start_bulk", "stop_bulk" -> "run/$project/$sprint"
        "stop_chat" -> "stop/$chat"
        "screen_on", "screen_off" -> "screen"
        "chat_model" -> "model/$chat"
        "move_chat" -> "move/${chat ?: "$project/$step"}"
        "project_account" -> "account/$project"
        "permission" -> "permission/$chat/$request"
        else -> "step/$project/$step/$sprint"
    }

    /** It opens a chat without a step, with its text as the first message. */
    val opensChat get() = action == "new_chat" || action == "new_project"
    val isMessage get() = action == "message" || action == "chat_message" || opensChat
    val waiting get() = result == null || result == "waiting"
}

class Ack(val result: String, val reason: String?, val at: OffsetDateTime? = null)

private val DECISIONS = setOf("checked", "checked_steps", "changes", "approve_step", "approve_sprint")

/**
 * A decision that is on its way for this step, or for its whole sprint: a second one must not be sent.
 * The other taps decide nothing about a step.
 */
fun List<Tap>.waitingFor(project: String, step: String?, sprint: Int?): Tap? = find {
    it.waiting && it.decides && it.project == project &&
        ((step != null && (it.step == step || step in it.steps)) || (it.action == "approve_sprint" && it.sprint == sprint))
}

/** After so long with no ack a tap never arrived: hubd refuses older ones too. */
private val LOST: Duration = Duration.ofDays(7)

/** How long "done" stays on the screen. */
private val SHOWN: Duration = Duration.ofMinutes(10)

/**
 * The taps of this phone. [own] is in the app's private storage and holds a copy of each one until its ack is there:
 * the app can be killed at any time. A copy named `.new` may not be in the vault yet and is written again; hubd does
 * the same id only once.
 */
class Outbox(private val own: File) {
    /**
     * Writes one tap into `phone/inbox/` of [vault], and before it the [pictures] it names. Throws [IOException] when
     * it cannot: then nothing is sent.
     */
    fun send(
        vault: File,
        key: String,
        action: String,
        fields: Map<String, Any?>,
        now: OffsetDateTime,
        pictures: List<File> = emptyList(),
    ): Tap? {
        // hubd goes by the ids: two taps in one second would be in a random order.
        val last = (files(".json") + files(".new")).maxOfOrNull { it.name }?.let(::timeOf)
        val taken = last != null && last.toEpochSecond() >= now.toEpochSecond()
        val id = tapId(if (taken) last.plusSeconds(1) else now)
        val named = pictures.map(::named)
        val all = if (named.isEmpty()) fields else fields + ("pictures" to named.map { it.second })
        val text = payload(id, now.truncatedTo(ChronoUnit.SECONDS).format(MOMENT), action, all)
        val tap = tapOf(JSONObject(text))
        // A plan is not refused: the newest of several wins. Nor is a message.
        val twice = when {
            tap.decides -> (tap.steps.ifEmpty { listOf(tap.step) }).any { all().waitingFor(tap.project, it, tap.sprint) != null }
            action == "answer" || action == "deadline" || action == "permission" -> all().any { it.waiting && it.target == tap.target }
            // An impatient second tap; with a `screen_off` between them, or for something else, it is a new one.
            action == "screen_on" -> all().lastOrNull { it.target == tap.target }
                ?.let { it.screenOnItsWay(now) && it.asksSame(tap) } == true
            // The same account again while the first tap waits; another one takes its place.
            action == "move_chat" || action == "project_account" ->
                all().lastOrNull { it.target == tap.target }?.let { it.waiting && it.account == tap.account } == true
            // Too old, the laptop does not do it any more: a new one can go.
            tap.startsOrStops || action == "stop_chat" -> all().any { it.action == action && it.target == tap.target && it.onItsWay(now) }
            else -> false
        }
        if (twice) return null
        val file = inboxText(text, sign(key, text))
        val unsent = File(own, "$id.new")
        try {
            // All of them whole before the tap: Syncthing may still bring the tap first, hubd waits then.
            if (!vault.isDirectory) throw IOException("no vault folder")
            for ((bytes, field) in named) write(File(vault, "phone/pictures/${field["name"]}"), bytes)
            write(unsent, file)
            deliver(vault, id, file)
        } catch (e: IOException) {
            unsent.delete()
            throw e
        }
        unsent.renameTo(File(own, "$id.json"))
        // What was said about an earlier try is old now.
        if (!tap.isMessage) all().filter { !it.waiting && it.target == tap.target }.forEach { drop(it.id) }
        return tap.copy(madeAt = now)
    }

    /**
     * `usage_open`: the usage page is open. hubd gives it no ack, so no copy is kept and nothing waits; when it cannot
     * be written the next one comes in a minute.
     */
    fun look(vault: File, key: String, now: OffsetDateTime) {
        val id = tapId(now)
        val text = payload(id, now.truncatedTo(ChronoUnit.SECONDS).format(MOMENT), "usage_open", emptyMap())
        try {
            deliver(vault, id, inboxText(text, sign(key, text)))
        } catch (_: IOException) {
            // No vault now.
        }
    }

    /** A picture under a new name, as the tap says it: each file belongs to one tap. */
    private fun named(picture: File): Pair<ByteArray, Map<String, Any?>> {
        val bytes = picture.readBytes()
        val name = ByteArray(16).also(SecureRandom()::nextBytes).hex() + "." + picture.extension
        val hash = MessageDigest.getInstance("SHA-256").digest(bytes).hex()
        return bytes to linkedMapOf("name" to name, "size" to bytes.size, "sha256" to hash)
    }

    private fun tapOf(body: JSONObject): Tap {
        fun text(key: String) = if (body.has(key) && !body.isNull(key)) body.getString(key) else null
        val action = body.getString("action")
        return Tap(
            id = body.getString("id"),
            action = action,
            project = text("project").orEmpty(), // a deadline and a profile have none
            step = text("step"),
            sprint = if (body.has("sprint")) body.getInt("sprint") else null,
            madeAt = OffsetDateTime.parse(body.getString("made_at")),
            text = text(
                when (action) {
                    "answer" -> "answer"
                    "profile" -> "choice"
                    "permission" -> "answer"
                    else -> "text"
                },
            ),
            question = text("question"),
            date = text("date"),
            mode = text("mode"),
            chat = text("chat"),
            place = text("place"),
            folder = text("folder"),
            model = text("model"),
            effort = text("effort"),
            name = text("name"),
            request = text("request"),
            pictures = body.optJSONArray("pictures")?.length() ?: 0,
            goal = text("goal"),
            app = text("app"),
            show = text("show"),
            account = text("account"),
            // Step id → done_at of a check, a list of ids of a bulk run.
            steps = body.optJSONObject("steps")?.keys()?.asSequence()?.toList()
                ?: body.optJSONArray("steps")?.let { list -> List(list.length()) { list.getString(it) } }.orEmpty(),
        )
    }

    /** Takes in the acks, sends what a kill cut off, drops what is old; the taps that are left, oldest first. */
    fun update(vault: File, acks: Map<String, Ack>, now: OffsetDateTime): List<Tap> {
        for (unsent in files(".new")) {
            try {
                deliver(vault, unsent.name.removeSuffix(".new"), unsent.readText())
                unsent.renameTo(File(own, unsent.name.removeSuffix(".new") + ".json"))
            } catch (_: IOException) {
                // No vault now: the next read tries again.
            }
        }
        for (tap in all()) {
            val ack = acks[tap.id]
            when {
                !tap.waiting -> {
                    // A refusal stays until Anis has seen it.
                    // A message stays until its chat shows it, see the chat screen.
                    val shown = if (tap.isMessage) LOST else SHOWN
                    // A refused answer to a question has no OK button: its card is gone with the page.
                    val over = tap.result == "done" || tap.action == "permission"
                    if (over && Duration.between(tap.resolvedAt, now) >= shown) drop(tap.id)
                }
                ack == null -> if (Duration.between(tap.madeAt, now) >= LOST) {
                    resolve(tap.id, Ack("refused", "It never arrived at the laptop."), now)
                }
                // Only a message has a "waiting" ack: the laptop has it, Claude not yet.
                ack.result != "waiting" || tap.result != "waiting" || tap.reason != ack.reason ->
                    resolve(tap.id, ack, now)
            }
        }
        return all()
    }

    fun all(): List<Tap> = (files(".json") + files(".new")).mapNotNull(::read).sortedBy { it.id }

    fun drop(id: String) {
        File(own, "$id.json").delete()
        File(own, "$id.new").delete()
        File(own, "$id.result").delete()
    }

    /** Another vault is another laptop's: its acks will never come. */
    fun forget() {
        own.listFiles()?.forEach { it.delete() }
    }

    private fun files(end: String) = own.listFiles { f -> f.name.endsWith(end) }.orEmpty().toList()

    private fun deliver(vault: File, id: String, text: String) {
        // Never make the vault itself: without it Syncthing has nothing to carry.
        if (!vault.isDirectory) throw IOException("no vault folder")
        write(File(vault, "phone/inbox/$id.json"), text)
    }

    /** Beside it, then renamed: nobody reads half a file. */
    private fun write(file: File, text: String) = write(file, text.toByteArray())

    private fun write(file: File, bytes: ByteArray) {
        val folder = file.parentFile!!
        if (!folder.isDirectory && !folder.mkdirs()) throw IOException("cannot make $folder")
        val tmp = File(file.path + ".tmp")
        tmp.writeBytes(bytes)
        if (!tmp.renameTo(file)) {
            tmp.delete()
            throw IOException("cannot write $file")
        }
    }

    private fun resolve(id: String, ack: Ack, now: OffsetDateTime) {
        val text = JSONObject().put("result", ack.result).put("reason", ack.reason).put("at", now.toString())
            .put("ack_at", ack.at?.toString()).toString()
        try {
            write(File(own, "$id.result"), text)
        } catch (_: IOException) {
            // The phone is full: it still says waiting, and the next read tries again.
        }
    }

    private fun read(file: File): Tap? = try {
        val tap = tapOf(JSONObject(JSONObject(file.readText()).getString("payload")))
        val id = tap.id
        val result = File(own, "$id.result").takeIf { it.isFile }?.let { JSONObject(it.readText()) }
        if (result == null) {
            tap
        } else {
            tap.copy(
                result = result.getString("result"),
                reason = if (result.has("reason")) result.getString("reason") else null,
                resolvedAt = OffsetDateTime.parse(result.getString("at")),
                ackAt = if (result.has("ack_at")) OffsetDateTime.parse(result.getString("ack_at")) else null,
            )
        }
    } catch (_: IOException) {
        null
    } catch (_: JSONException) {
        null
    } catch (_: DateTimeParseException) {
        null
    }
}

private val MOMENT = DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ssxxx")
