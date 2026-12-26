package dev.anis.sprinthub

import java.time.Duration
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale
import kotlin.math.roundToInt
import org.json.JSONException
import org.json.JSONObject

/** How much of the Claude accounts is used and what takes the PC, as docs/phone-format.md says. */

class Limit(val percent: Int, val level: String, val resetsAt: OffsetDateTime?)

/** [fiveHour] or [week] null: not known, never shown as 0. [login] null: a laptop before 1.0.0, it does not say. */
class Account(
    val name: String,
    val fiveHour: Limit?,
    val week: Limit?,
    val at: OffsetDateTime?,
    val why: String?,
    /** What Anis calls it, and its colour in the theme; null: he set none. */
    val title: String? = null,
    val color: String? = null,
    val login: Boolean? = null,
)

/** A value the PC does not say is null. */
class Pc(
    val cpu: Double?,
    val ram: Double?,
    val ramTotal: Double?,
    val heat: Int?,
    val fan: Int?,
    val disk: Double?,
    val battery: Int?,
    val plugged: Boolean?,
)

class Program(val name: String, val ram: Double?, val cpu: Double?)

/** A run, a chat or a job of a project. */
class Taker(val kind: String, val id: String, val title: String, val ram: Double?, val cpu: Double?, val programs: List<Program>)

/** [project] null: chats without a project. */
class Share(val project: String?, val ram: Double?, val cpu: Double?, val items: List<Taker>)

class Resources(
    val at: OffsetDateTime,
    val pc: Pc,
    /** One point a minute, oldest first, per `cpu`, `ram`, `heat` and `fan`. */
    val line: Map<String, List<Double?>>,
    val projects: List<Share>,
    /** What is not of hubd. */
    val other: Pair<Double?, Double?>,
)

private fun JSONObject.number(key: String): Double? = orNull(key) { getDouble(it) }

private fun JSONObject.whole(key: String): Int? = number(key)?.roundToInt()

private fun JSONObject.moment(key: String): OffsetDateTime? = orNull(key) { OffsetDateTime.parse(getString(it)) }

fun accountOf(it: JSONObject): Account {
    fun limit(key: String): Limit? = it.orNull(key) { k -> getJSONObject(k) }
        ?.let { l -> Limit(l.getInt("percent"), l.getString("level"), l.moment("resets_at")) }
    return Account(
        it.getString("account"),
        limit("five_hour"),
        limit("week"),
        it.moment("at"),
        it.orNull("why") { key -> getString(key) },
        it.opt("title") as? String,
        it.opt("color") as? String,
        it.opt("login") as? Boolean,
    )
}

fun resourcesOf(it: JSONObject): Resources {
    val pc = it.getJSONObject("pc")
    val line = it.getJSONObject("line")
    val other = it.getJSONObject("other")
    return Resources(
        at = OffsetDateTime.parse(it.getString("at")),
        pc = Pc(
            pc.number("cpu"),
            pc.number("ram"),
            pc.number("ram_total"),
            pc.whole("heat"),
            pc.whole("fan"),
            pc.number("disk"),
            pc.whole("battery"),
            pc.orNull("plugged") { key -> getBoolean(key) },
        ),
        line = line.keys().asSequence().associateWith { name ->
            val points = line.getJSONArray(name)
            List(points.length()) { n -> if (points.isNull(n)) null else points.getDouble(n) }
        },
        projects = it.objects("projects").map { p ->
            Share(
                p.orNull("project") { key -> getString(key) },
                p.number("ram"),
                p.number("cpu"),
                p.objects("items").map { item ->
                    Taker(
                        item.getString("kind"),
                        item.getString("id"),
                        item.getString("title"),
                        item.number("ram"),
                        item.number("cpu"),
                        item.objects("programs").map { g -> Program(g.getString("name"), g.number("ram"), g.number("cpu")) },
                    )
                },
            )
        }.distinctBy { p -> p.project },
        other = other.number("ram") to other.number("cpu"),
    )
}

/** `phone/resources.json`. Null: it cannot be read, or is of a newer laptop. */
fun parseResources(text: String): Resources? = try {
    val root = JSONObject(text)
    if (root.getInt("version") > VERSION) null else root.optJSONObject("resources")?.let(::resourcesOf)
} catch (_: JSONException) {
    null
} catch (_: java.time.format.DateTimeParseException) {
    null
}

/** The newer of the two: `resources.json` stays when the page is closed, `state.json` goes on. */
fun newer(state: Resources?, live: Resources?): Resources? =
    listOfNotNull(state, live).maxByOrNull { it.at.toInstant() }

/** hubd asks Claude every 5 minutes: after two missed ones the numbers are old. */
fun accountOld(at: OffsetDateTime?, now: OffsetDateTime): Boolean = at == null || Duration.between(at, now) >= OLD

/** While the page is open new numbers come every 10 seconds, and arrive about 15 seconds old. */
private val PC_OLD: Duration = Duration.ofMinutes(1)

fun pcOld(at: OffsetDateTime, now: OffsetDateTime): Boolean = Duration.between(at, now) >= PC_OLD

/** How old a number is, also when the laptop's clock is a bit ahead. */
fun agoText(at: OffsetDateTime?, now: OffsetDateTime): String {
    if (at == null) return "never read"
    val ago = Duration.between(at, now).coerceAtLeast(Duration.ZERO)
    return if (ago.toMinutes() < 1) "${ago.seconds} s ago" else "${span(ago)} ago"
}

/** Null: not known, also when the limit has started again since. */
fun percentOf(limit: Limit?, now: OffsetDateTime): Int? =
    limit?.takeIf { it.resetsAt == null || it.resetsAt.isAfter(now) }?.percent

private val CLOCK = DateTimeFormatter.ofPattern("HH:mm", Locale.ENGLISH)
private val DAY_CLOCK = DateTimeFormatter.ofPattern("EEE HH:mm", Locale.ENGLISH)

/** `new at 17:40`, `new Fri 16:00`: when the limit starts again. */
fun resetText(limit: Limit?, now: OffsetDateTime, zone: ZoneId = ZoneId.systemDefault()): String? {
    val at = limit?.resetsAt?.takeIf { it.isAfter(now) }?.atZoneSameInstant(zone) ?: return null
    val today = now.atZoneSameInstant(zone).toLocalDate()
    return if (at.toLocalDate() == today) "new at ${CLOCK.format(at)}" else "new ${DAY_CLOCK.format(at)}"
}

/** In the bulk sheet: `claude account: 5 h 62 %, week 84 % used, 3 min ago`. */
fun accountLine(name: String, account: Account?, now: OffsetDateTime): String {
    fun used(limit: Limit?) = percentOf(limit, now)?.let { "$it %" } ?: "not known"
    return "$name account: 5 h ${used(account?.fiveHour)}, week ${used(account?.week)} used, ${agoText(account?.at, now)}"
}

/** The worse of the two limits, for its colour. */
fun worst(account: Account?, now: OffsetDateTime): String? = listOfNotNull(account?.fiveHour, account?.week)
    .filter { percentOf(it, now) != null }
    .maxByOrNull { it.percent }?.level

/** What Settings says of an account: whether it works, never its numbers. */
fun worksText(account: Account): String = when {
    account.why != null -> account.why
    account.at == null -> "not known"
    else -> "works"
}

fun gbText(gb: Double?): String = if (gb == null) "? GB" else String.format(Locale.ENGLISH, "%.1f GB", gb)

fun cpuText(cpu: Double?): String = if (cpu == null) "? %" else "${cpu.roundToInt()} %"

/** Who takes it: `4.0 GB  27 %`. */
fun takesText(ram: Double?, cpu: Double?): String = "${gbText(ram)}  ${cpuText(cpu)}"

private const val BLOCKS = "▁▂▃▄▅▆▇█"

/** The last points as a small line, from [low] to [high]; a gap where there is none. */
fun spark(points: List<Double?>, low: Double, high: Double): String = points.takeLast(12).joinToString("") { point ->
    if (point == null || high <= low) {
        " "
    } else {
        BLOCKS[((point - low) / (high - low) * BLOCKS.lastIndex).roundToInt().coerceIn(0, BLOCKS.lastIndex)].toString()
    }
}
