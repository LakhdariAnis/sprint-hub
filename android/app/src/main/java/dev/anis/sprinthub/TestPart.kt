package dev.anis.sprinthub

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.Row
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.net.toUri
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

/** An address Tailscale gives out: 100.64.0.0/10 or fd7a:115c:a1e0::/48. */
fun isTailscale(ip: ByteArray): Boolean = when (ip.size) {
    4 -> ip[0] == 100.toByte() && ip[1].toInt() and 0xc0 == 64
    16 -> ip.take(6) == listOf(0xfd, 0x7a, 0x11, 0x5c, 0xa1, 0xe0).map(Int::toByte)
    else -> false
}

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

fun Tap.asksSame(other: Tap) =
    project == other.project && step == other.step && app == other.app && show == other.show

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

    /** Shared for another step, or (null) for none. */
    data class Other(val step: String?) : Trying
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

/** The only app the password is given to (docs/decisions/0006). */
private const val AVNC = "com.gaurav.avnc"
private const val AVNC_PAGE = "https://f-droid.org/packages/$AVNC/"

private fun Context.view(link: String, only: String?): Boolean = try {
    startActivity(Intent(Intent.ACTION_VIEW, link.toUri()).setPackage(only))
    true
} catch (_: ActivityNotFoundException) {
    false
}

/** False: AVNC is not on this phone. */
fun Context.openAvnc(link: String): Boolean = view(link, AVNC)

/** What to say when [openAvnc] could not. */
@Composable
fun NoAvnc() {
    val context = LocalContext.current
    Words("AVNC, the app that shows the screen, is not installed.", color = Ink.orange, size = 15.sp)
    Button("get AVNC") { context.view(AVNC_PAGE, null) }
}

/** On every page while the laptop shows its screen. */
@Composable
fun ScreenStrip(screen: Shared?, now: OffsetDateTime) {
    val phone = LocalPhone.current
    val line = screenLine(screen, phone.taps, now) ?: return
    val off = phone.link == Link.READY && phone.taps.none { it.action == "screen_off" && it.waiting }
    Box(
        (if (off) Modifier.clickable(role = Role.Button) { phone.send("screen_off", emptyMap()) } else Modifier)
            .heightIn(min = 48.dp)
            .padding(horizontal = 10.dp, vertical = 4.dp),
        Alignment.CenterStart,
    ) { Warn(if (off) "$line. [\u00A0turn\u00A0off\u00A0]" else line, Ink.yellow) }
}

/** The panel in the report of a finished step that has something to try. */
@Composable
fun TestPanel(step: Step, screen: Shared?, laptopSeen: OffsetDateTime, now: OffsetDateTime) {
    val phone = LocalPhone.current
    val state = trying(step, screen, phone.taps, phone.link, phone.vnc, phone.tailnet, laptopSeen, now) ?: return
    val test = step.test ?: return
    val context = LocalContext.current
    // Per share: a new one is opened for the first time.
    var opened by rememberSaveable(screen?.until?.toString()) { mutableStateOf(false) }
    var missing by rememberSaveable { mutableStateOf(false) }
    val ask = { phone.send("screen_on", screenOnFields(step)) }
    val off = { phone.send("screen_off", emptyMap()) }
    val type = if (test.opens) "" else " There, type: ${test.text}"
    when (state) {
        Trying.LaptopOff -> TryCard("the laptop is off", "You can test when it is on again.", Ink.orange)
        Trying.NoTailscale ->
            TryCard("no way to the laptop", "Tailscale is off on this phone. Turn it on and come back.", Ink.red)
        is Trying.Offer -> TryCard(
            if (state.refused == null) "try it yourself" else "the laptop said no",
            state.refused ?: "Try this step on the laptop, from here.",
            if (state.refused == null) Ink.green else Ink.red,
        ) { Button(if (state.refused == null) "test" else "try again", main = true, onClick = ask) }
        Trying.Waiting -> TryCard("the laptop gets ready...", "It turns its screen share on.", Ink.blue) {
            Button("stop", onClick = off)
        }
        is Trying.Ready -> TryCard(
            if (opened) "the screen is on" else "ready",
            if (opened) {
                "Look again, or say how it was: checked and changes turn it off too.$type"
            } else {
                "Only this phone gets in. The password is filled in for you.$type"
            },
            Ink.green,
        ) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(if (opened) "open again" else "open the screen", Modifier.weight(2f), main = true) {
                    missing = !context.openAvnc(state.link)
                    if (!missing) opened = true
                }
                if (opened) Button("done", Modifier.weight(1f), onClick = off)
            }
            if (missing) NoAvnc()
        }
        Trying.Unreadable -> TryCard(
            "the password cannot be read",
            "Turn it off and test again. If it stays so, pair this phone again.",
            Ink.red,
        ) { Button("turn off", onClick = off) }
        Trying.Closing -> TryCard("turning the screen off...", "Waits for the laptop.", Ink.blue)
        is Trying.Other -> TryCard(
            state.step?.let { "the screen is shared for step $it" } ?: "the screen is shared already",
            "Turn it off to test this one.",
            Ink.orange,
        ) { Button("turn off", onClick = off) }
    }
}

@Composable
fun TryCard(label: String, text: String, tint: Color, buttons: @Composable () -> Unit = {}) = Card(tint = tint) {
    Words(label, color = tint, size = 13.sp, mono = true)
    Words(text)
    buttons()
}
