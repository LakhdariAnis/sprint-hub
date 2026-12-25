package dev.anis.sprinthub

import java.net.URLEncoder
import java.security.GeneralSecurityException
import java.time.Duration
import java.time.OffsetDateTime
import java.time.format.DateTimeParseException
import java.util.Base64
import javax.crypto.Cipher
import javax.crypto.Mac
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec
import org.json.JSONException
import org.json.JSONObject

/** Try a step on the PC's own screen: docs/phone-format.md, "The screen of the PC". */

private fun hmac(key: ByteArray, data: ByteArray): ByteArray =
    Mac.getInstance("HmacSHA256").run {
        init(SecretKeySpec(key, "HmacSHA256"))
        doFinal(data)
    }

/**
 * The link for the VNC app, out of `screen.secret`. Host, port and password are only in there, so nobody can point the
 * phone at another PC. Null: another key, somebody changed it, or its time is over.
 */
fun vncLink(key: String, secret: String, now: OffsetDateTime): String? = try {
    val data = Base64.getDecoder().decode(secret)
    // HKDF-SHA256 with no salt, one block.
    val aes = hmac(hmac(ByteArray(32), key.toByteArray()), "sprint-hub screen v1".toByteArray() + 1.toByte())
    val cipher = Cipher.getInstance("AES/GCM/NoPadding")
    cipher.init(Cipher.DECRYPT_MODE, SecretKeySpec(aes, "AES"), GCMParameterSpec(128, data, 0, 12))
    val what = JSONObject(String(cipher.doFinal(data, 12, data.size - 12)))
    fun part(name: String) = URLEncoder.encode(what.getString(name), "UTF-8")
    "vnc://${what.getString("host")}:${what.getInt("port")}?VncUsername=${part("user")}&VncPassword=${part("password")}&ConnectionName=laptop"
        .takeIf { OffsetDateTime.parse(what.getString("until")).isAfter(now) }
} catch (_: GeneralSecurityException) {
    null
} catch (_: IllegalArgumentException) {
    null // not Base64, or too short
} catch (_: JSONException) {
    null
} catch (_: DateTimeParseException) {
    null
}

/** hubd does a `screen_on` only this long after it was made. */
private val COUNTS: Duration = Duration.ofMinutes(5)

/** How long a refusal stays in the panel. */
private val REFUSED: Duration = Duration.ofMinutes(10)

fun Tap.screenOnItsWay(now: OffsetDateTime) = action == "screen_on" && waiting && Duration.between(madeAt, now) < COUNTS

/** `apart`: a small desktop that only the phone sees. */
fun screenOnFields(step: Step) = linkedMapOf<String, Any?>("project" to step.project, "step" to step.step, "show" to "apart")

/** The share as it counts now. Null: off, or its time is over. */
fun liveScreen(screen: Shared?, now: OffsetDateTime): Shared? = screen?.takeIf { it.until.isAfter(now) }

fun minutesLeft(screen: Shared, now: OffsetDateTime): Long = (Duration.between(now, screen.until).seconds + 59) / 60

private fun List<Tap>.closing() = any { it.action == "screen_off" && it.waiting }

/** What the panel in the report says. */
sealed interface Trying {
    data object LaptopOff : Trying
    data object NoTailscale : Trying

    /** [refused]: why the laptop did not do the last tap. */
    data class Offer(val refused: String?) : Trying
    data object Waiting : Trying
    data class Ready(val link: String) : Trying
    data object Unreadable : Trying
    data object Closing : Trying

    /** Shared for another step. */
    data class Other(val step: String) : Trying
}

/** Null: no panel. [link]: of [vncLink]; [tailnet]: this phone has a Tailscale address. */
fun trying(
    step: Step,
    screen: Shared?,
    taps: List<Tap>,
    phone: Link,
    link: String?,
    tailnet: Boolean,
    laptopSeen: OffsetDateTime,
    now: OffsetDateTime,
): Trying? {
    if (step.state != "done" || step.test == null || phone != Link.READY) return null
    val on = liveScreen(screen, now)
    val last = taps.lastOrNull { it.action == "screen_on" && it.project == step.project && it.step == step.step }
    return when {
        on != null && taps.closing() -> Trying.Closing
        on != null && (on.project != step.project || on.step != step.step) -> Trying.Other(on.step)
        on == null && isOld(laptopSeen, now) -> Trying.LaptopOff
        !tailnet -> Trying.NoTailscale
        on != null -> link?.let(Trying::Ready) ?: Trying.Unreadable
        // A `screen_off` made after it takes it back.
        last != null && last.screenOnItsWay(now) && taps.none { it.action == "screen_off" && it.id > last.id } -> Trying.Waiting
        else -> Trying.Offer(
            last?.takeIf { it.result == "refused" && Duration.between(it.resolvedAt, now) < REFUSED }?.reason,
        )
    }
}

/** The line on every page while the laptop shows its screen; null: it does not. */
fun screenLine(screen: Shared?, taps: List<Tap>, now: OffsetDateTime): String? {
    val on = liveScreen(screen, now) ?: return null
    return if (taps.closing()) {
        "turning the screen off, waits for the laptop"
    } else {
        "the laptop shows its screen, ${minutesLeft(on, now)} min left"
    }
}

/** *Checked* or *Ask changes* for the step that is tried ends the test too. */
fun endsTest(action: String, fields: Map<String, Any?>, screen: Shared?, taps: List<Tap>, now: OffsetDateTime): Boolean {
    if (action !in ENDS) return false
    val steps = (fields["steps"] as? Map<*, *>)?.keys ?: setOf(fields["step"])
    fun of(project: String?, step: String?) = project == fields["project"] && step in steps
    if (taps.closing()) return false
    return liveScreen(screen, now)?.let { of(it.project, it.step) } == true ||
        taps.any { it.screenOnItsWay(now) && of(it.project, it.step) }
}

private val ENDS = setOf("checked", "checked_steps", "changes", "approve_step")
