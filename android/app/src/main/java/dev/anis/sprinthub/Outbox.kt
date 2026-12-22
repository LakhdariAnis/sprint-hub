package dev.anis.sprinthub

import java.io.File
import java.io.IOException
import java.security.SecureRandom
import java.time.Duration
import java.time.OffsetDateTime
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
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
    return mac.doFinal(text.toByteArray()).joinToString("") { "%02x".format(it) }
}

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
    /** What a `message` says. */
    val text: String? = null,
    /** When the laptop said [result]. */
    val ackAt: OffsetDateTime? = null,
) {
    val isMessage get() = action == "message"
    val waiting get() = result == null || result == "waiting"
}

class Ack(val result: String, val reason: String?, val at: OffsetDateTime? = null)

/**
 * A tap that is on its way for this step, or for its whole sprint: a second one must not be sent.
 * A message is not such a tap: several can wait, and they decide nothing.
 */
fun List<Tap>.waitingFor(project: String, step: String?, sprint: Int?): Tap? = find {
    it.waiting && !it.isMessage && it.project == project &&
        ((step != null && it.step == step) || (it.action == "approve_sprint" && it.sprint == sprint))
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
    /** Writes one tap into `phone/inbox/` of [vault]. Throws [IOException] when it cannot: then nothing is sent. */
    fun send(
        vault: File,
        key: String,
        action: String,
        fields: Map<String, Any?>,
        now: OffsetDateTime,
    ): Tap? {
        val project = fields["project"] as String
        val step = fields["step"] as String?
        val sprint = fields["sprint"] as Int?
        val message = action == "message"
        if (!message && all().waitingFor(project, step, sprint) != null) return null
        val id = tapId(now)
        val text = payload(id, now.truncatedTo(ChronoUnit.SECONDS).format(MOMENT), action, fields)
        val file = inboxText(text, sign(key, text))
        val unsent = File(own, "$id.new")
        try {
            write(unsent, file)
            deliver(vault, id, file)
        } catch (e: IOException) {
            unsent.delete()
            throw e
        }
        unsent.renameTo(File(own, "$id.json"))
        // What was said about an earlier try is old now.
        all().filter { !message && !it.isMessage && !it.waiting }
            .filter { it.project == project && it.step == step && it.sprint == sprint }
            .forEach { drop(it.id) }
        return Tap(id, action, project, step, sprint, now, text = fields["text"] as String?)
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
                    if (tap.result == "done" && Duration.between(tap.resolvedAt, now) >= shown) drop(tap.id)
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
    private fun write(file: File, text: String) {
        val folder = file.parentFile!!
        if (!folder.isDirectory && !folder.mkdirs()) throw IOException("cannot make $folder")
        val tmp = File(file.path + ".tmp")
        tmp.writeText(text)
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
        val body = JSONObject(JSONObject(file.readText()).getString("payload"))
        val id = body.getString("id")
        val tap = Tap(
            id = id,
            action = body.getString("action"),
            project = body.getString("project"),
            step = if (body.has("step")) body.getString("step") else null,
            sprint = if (body.has("sprint")) body.getInt("sprint") else null,
            madeAt = OffsetDateTime.parse(body.getString("made_at")),
            text = if (body.has("text") && body.getString("action") == "message") body.getString("text") else null,
        )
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
    } catch (_: java.time.format.DateTimeParseException) {
        null
    }
}

private val MOMENT = DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ssxxx")
