package dev.anis.sprinthub

import androidx.compose.runtime.Composable
import androidx.compose.ui.unit.sp
import java.time.OffsetDateTime
import java.time.ZoneId

/** Where the pictures wait that another app shared, until Anis says which chat they are for. No field has this name. */
const val SHARED = "share"

/**
 * Whether an address another app gave may be read. Only what Android lets that app hand over: no path of a file, and
 * not [own], which writes into this app.
 */
fun fromOutside(scheme: String?, authority: String?, own: String): Boolean =
    // "0@authority" reaches the same provider.
    scheme == "content" && authority != null && authority.substringAfterLast('@') != own

/** A chat the shared pictures can go to: its page, and the name of its field. */
class Target(val place: String, val field: String, val title: String, val under: String?)

/** A new one first, then the chats without a step, then the steps that have one. */
fun targets(state: State, taps: List<Tap>, now: OffsetDateTime, zone: ZoneId): List<Target> {
    val talks = talkRows(state.chats, taps, now, zone) { _, _ -> true }
        // One the laptop does not have yet takes no message.
        .filter { row -> state.chats.any { it.chat == row.key } }
        .map { Target("$TALK:${it.key}", "talk:${it.key}", it.title, it.under) }
    val steps = state.projects.flatMap { project ->
        project.groups.flatMap { it.steps }.filter { it.chat != null || it.run != null }
            .map { Target("$CHAT:${it.key}", "msg:${it.key}", it.title, "${project.name} ${it.step}") }
    }
    return listOf(Target(NEW_CHAT, "newchat", "New chat", null)) + talks + steps
}

/** *Share* in another app ends here, after the finger: which chat? */
@Composable
fun ShareSheet(state: State?, now: OffsetDateTime, go: (String) -> Unit) {
    val pics = LocalPics.current
    val phone = LocalPhone.current
    val count = pics.of(SHARED).size
    val problem = pics.problem(SHARED)
    if (count == 0 && !pics.busy(SHARED) && problem == null) return
    Sheet("Send to which chat?", { pics.clear(SHARED) }) {
        problem?.let { Words(it, color = Ink.orange, size = 14.sp) }
        if (count > 0) Words(if (count == 1) "1 picture" else "$count pictures", color = Ink.soft, size = 14.sp)
        val cannot = linkText(phone.link)
        when {
            cannot != null -> Words(cannot, color = Ink.yellow, size = 14.sp)
            state == null -> Words("Nothing from the laptop yet.", color = Ink.yellow, size = 14.sp)
            count > 0 -> {
                val all = targets(state, phone.taps, now, ZoneId.systemDefault())
                Rows {
                    for (one in all) {
                        ItemRow(one.title, number = ">_", under = one.under, last = one === all.last()) {
                            pics.move(SHARED, one.field)
                            go(one.place)
                        }
                    }
                }
            }
        }
    }
}
