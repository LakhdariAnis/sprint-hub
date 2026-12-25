package dev.anis.sprinthub

import android.content.Context
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.lazy.items
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.edit
import java.time.Duration
import java.time.OffsetDateTime

/** Apps of the laptop and its whole screen, for no step: docs/phone-format.md, "The screen of the PC". */

/** These can always be opened and are not in `apps`. */
val ALWAYS = listOf("files", "browser", "terminal")

private const val RECENT = 20

/** [app] first, then the ones used before it. */
fun used(recent: List<String>, app: String): List<String> = (listOf(app) + (recent - app)).take(RECENT)

/** What `all apps` shows for what is typed: the ones used last on top, the others as the laptop has them. */
fun appList(apps: List<PcApp>, recent: List<String>, typed: String): List<PcApp> = apps
    .filter { it.name.contains(typed.trim(), ignoreCase = true) }
    .sortedBy { app -> recent.indexOf(app.id).let { if (it < 0) recent.size else it } }

fun appFields(app: String) = linkedMapOf<String, Any?>("app" to app)

val wholeFields = linkedMapOf<String, Any?>("show" to "whole")

/** What the Laptop page says. [refused]: why the laptop did not do the last tap. */
sealed interface LaptopState {
    data object Off : LaptopState
    data object NoTailscale : LaptopState
    data class Idle(val refused: String?) : LaptopState
    data object Waiting : LaptopState

    /** [link] null: the password cannot be read. */
    data class On(val link: String?, val whole: Boolean, val minutes: Long, val refused: String?) : LaptopState
    data object Closing : LaptopState
}

/** Null: this phone cannot send. The rest as in [trying]. */
fun laptopState(
    screen: Shared?,
    taps: List<Tap>,
    phone: Link,
    link: String?,
    tailnet: Boolean,
    laptopSeen: OffsetDateTime,
    now: OffsetDateTime,
): LaptopState? {
    if (phone != Link.READY) return null
    val on = liveScreen(screen, now)
    val last = taps.lastOrNull { it.action == "screen_on" && it.step == null }
    val refused = last?.takeIf { it.result == "refused" && Duration.between(it.resolvedAt, now) < Duration.ofMinutes(10) }?.reason
    val stopped = last != null && taps.any { it.action == "screen_off" && it.id > last.id }
    return when {
        on != null && taps.any { it.action == "screen_off" && it.waiting } -> LaptopState.Closing
        on == null && isOld(laptopSeen, now) -> LaptopState.Off
        !tailnet -> LaptopState.NoTailscale
        last != null && !stopped && last.screenOnItsWay(now) -> LaptopState.Waiting
        on != null -> LaptopState.On(link, on.show == "whole", minutesLeft(on, now), refused)
        else -> LaptopState.Idle(refused)
    }
}

/** The line of the tile on the + page. */
fun laptopLine(screen: Shared?, now: OffsetDateTime): String =
    liveScreen(screen, now)?.let { "shows its screen, ${minutesLeft(it, now)} min left" } ?: "files, browser, its screen"

/** After this long the answer to a tap opens nothing by itself any more: AVNC must not come up out of nowhere. */
private val FRESH: Duration = Duration.ofMinutes(1)

/** What to do about the tap that was just made: open the screen now, go on waiting (null), or forget it (false). */
fun opensNow(tap: Tap?, link: String?, now: OffsetDateTime): Boolean? = when {
    tap == null -> null // not in the list yet
    tap.waiting -> null
    tap.result != "done" || Duration.between(tap.resolvedAt, now) >= FRESH -> false
    else -> if (link != null) true else null
}

private const val HELP = "Super is in AVNC's row of extra keys. Hold it to lock it."

/** Opens an app of the laptop or its whole screen with one tap, then AVNC by itself. */
@Composable
fun LaptopPage(seen: Seen, now: OffsetDateTime, folder: String) {
    val phone = LocalPhone.current
    val context = LocalContext.current
    val prefs = remember { context.getSharedPreferences("app", Context.MODE_PRIVATE) }
    var recent by remember { mutableStateOf(prefs.getString("recentApps", null)?.split('\n').orEmpty()) }
    var all by rememberSaveable { mutableStateOf(false) }
    var typed by rememberSaveable { mutableStateOf("") }
    // The tap whose answer opens AVNC.
    var wanted by rememberSaveable { mutableStateOf<String?>(null) }
    var missing by rememberSaveable { mutableStateOf(false) }
    val tap = phone.taps.find { it.id == wanted }
    LaunchedEffect(wanted, tap?.result, phone.vnc) {
        if (wanted == null) return@LaunchedEffect
        val open = opensNow(tap, phone.vnc, OffsetDateTime.now()) ?: return@LaunchedEffect
        wanted = null
        if (open) missing = !context.openAvnc(phone.vnc!!)
    }
    fun ask(fields: Map<String, Any?>) {
        missing = false
        phone.post("screen_on", fields, emptyList()) { sent -> sent?.let { wanted = it.id } }
    }
    fun app(id: String) {
        recent = used(recent, id)
        prefs.edit { putString("recentApps", recent.joinToString("\n")) }
        all = false
        typed = ""
        ask(appFields(id))
    }
    val off = {
        wanted = null
        phone.send("screen_off", emptyMap())
    }
    BackHandler(all) { all = false }
    Screen(seen, folder) {
        val state = seen.state ?: return@Screen
        val at = laptopState(state.screen, phone.taps, phone.link, phone.vnc, phone.tailnet, state.writtenAt, now)
            ?: return@Screen
        if (state.apps == null) {
            item(key = "old") { Card { Words("The laptop's sprint-hub is older and opens no app. Update it.", color = Ink.orange) } }
            return@Screen
        }
        if (missing) item(key = "avnc") { Card { NoAvnc() } }
        item(key = "state") {
            when (at) {
                LaptopState.Off -> TryCard("the laptop is off", "Its apps open when it is on again.", Ink.orange)
                LaptopState.NoTailscale ->
                    TryCard("no way to the laptop", "Tailscale is off on this phone. Turn it on and come back.", Ink.red)
                LaptopState.Waiting -> TryCard("the laptop gets ready...", "AVNC opens by itself.", Ink.blue) {
                    Button("stop", onClick = off)
                }
                is LaptopState.On -> TryCard(
                    "the screen is on, ${at.minutes} min left",
                    at.refused?.let { "The laptop said no: $it" }
                        ?: if (at.link == null) "The password cannot be read. Turn it off and try again." else "Only this phone gets in.",
                    if (at.refused == null && at.link != null) Ink.green else Ink.red,
                ) {
                    at.link?.let { link -> Button("open again", main = true) { missing = !context.openAvnc(link) } }
                    Button("turn off", onClick = off)
                    if (!at.whole) Words("Turning it off closes the apps there. What is not saved is lost.", color = Ink.soft, size = 13.sp)
                }
                LaptopState.Closing -> TryCard("turning the screen off...", "Waits for the laptop.", Ink.blue)
                is LaptopState.Idle -> at.refused?.let { TryCard("the laptop said no", it, Ink.red) }
                    ?: Words("An app opens on a screen of its own, the laptop's screen stays as it is.", color = Ink.soft)
            }
        }
        // Nothing to tap while it cannot be reached, or while it is busy with the last tap.
        if (at !is LaptopState.Idle && at !is LaptopState.On) return@Screen
        if (all) {
            item(key = "search") { TextBox(typed, "Search the apps", { typed = it }) }
            val found = appList(state.apps, recent, typed)
            if (found.isEmpty()) item(key = "none") { Words("No app has this name.", color = Ink.soft) }
            items(found, key = { "app:${it.id}" }) { Button(it.name, asIs = true) { app(it.id) } }
            return@Screen
        }
        item(key = "apps") {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                for (id in ALWAYS) Button(id, main = true) { app(id) }
                Button("all apps") { all = true }
                Button("whole screen") { ask(wholeFields) }
                Words("Whole screen: everything on the laptop can be seen and used.", color = Ink.orange, size = 13.sp)
                Words(HELP, color = Ink.soft, size = 13.sp)
            }
        }
    }
}
