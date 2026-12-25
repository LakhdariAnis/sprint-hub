package dev.anis.sprinthub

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
