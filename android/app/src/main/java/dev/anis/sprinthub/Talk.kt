package dev.anis.sprinthub

import java.io.File
import java.time.OffsetDateTime
import java.time.ZoneId

/** A chat without a step, from `chats` in `state.json` (docs/phone-format.md). New in 0.10.0. */
class Talk(
    val chat: String,
    val project: String?,
    /** The general folder it runs in. With [project] null too it is a chat of the PC with no folder. */
    val place: String?,
    val title: String,
    val model: String,
    val effort: String,
    val usedAt: OffsetDateTime?,
    /** `running`, `asks` or null: Claude waits for him. */
    val run: String?,
    val error: String?,
    /** Its chat file from the vault's root, null: not there yet. */
    val file: String?,
    /** The `new_chat` or `new_project` tap that opened it. */
    val action: String?,
    /** Any other folder of the PC it runs in, `~/…`. */
    val folder: String? = null,
    /** When Claude wrote its report (docs/phone-format.md, Reports of chats). Null: none, or an older laptop. */
    val reportAt: OffsetDateTime? = null,
    /** The Claude account it is in. Null: a laptop before 1.0.0. */
    val account: String? = null,
    val full: Full? = null,
    val move: Move? = null,
    /** The ids it had before: a move to another account gives it a new one. */
    val was: List<String> = emptyList(),
) {
    /** All the ids it is known by: a tap or a page can still have an old one. */
    val ids get() = was + chat

    /** The one that never changes: for what the phone keeps about it. */
    val firstId get() = was.firstOrNull() ?: chat
}

/** A chat is named by its id, or by the tap that opened it: that one is known before the laptop has the chat. */
fun talkOf(talks: List<Talk>, key: String): Talk? = talks.find { key in it.ids || it.action == key }

/** The new chats of this phone that the laptop's list does not have (yet, or ever: refused). Newest first. */
fun newChats(talks: List<Talk>, taps: List<Tap>): List<Tap> {
    val there = talks.mapNotNull { it.action }.toSet()
    return taps.filter { it.action == "new_chat" && it.id !in there }.sortedByDescending { it.id }
}

/** A chat page with no chat behind it: what to say. [opening]: the tap that started it, null: none is left. */
fun missingTalk(opening: Tap?): String? = when {
    opening == null -> "This chat is not on this phone any more. It is on the laptop."
    // The laptop made it, but its list does not have it: without this the page shows only his message and no field.
    opening.result == "done" -> "The laptop has not sent this chat yet."
    else -> null
}

/** The messages of this phone in this chat that its file does not show yet, in the order they were written. */
fun talkMessages(talk: Talk?, key: String, chat: Chat?, taps: List<Tap>): List<Tap> {
    val shown = chat?.messages?.mapNotNull { it.action }?.toSet().orEmpty()
    val opened = talk?.action ?: key
    return taps.filter { it.isMessage && (it.id == opened || (talk != null && it.chat in talk.ids)) && it.id !in shown }
        .sortedBy { it.id }
}

/** One row of a list of chats. */
class TalkRow(val key: String, val title: String, val end: String, val under: String?, val waits: Boolean)

/** The new ones of this phone first, then the laptop's in its order. [of]: which ones, by project and place. */
fun talkRows(
    talks: List<Talk>,
    taps: List<Tap>,
    now: OffsetDateTime,
    zone: ZoneId,
    of: (project: String?, place: String?) -> Boolean,
): List<TalkRow> = newChats(talks, taps).filter { of(it.project.ifEmpty { null }, it.place) }.map {
    TalkRow(it.id, chatTitle(it.text.orEmpty()), atText(it.madeAt, now, zone), messageState(it, now, zone), it.waiting)
} + talks.filter { of(it.project, it.place) }.map {
    val end = it.usedAt?.let { at -> atText(at, now, zone) }.orEmpty()
    TalkRow(it.chat, it.title, end, talkState(it), it.run == "asks")
}

fun talkState(talk: Talk): String? = when (talk.run) {
    "running" -> "Claude works"
    "asks" -> "Claude waits for a permission"
    else -> talk.error
}

fun chatTitle(text: String): String = text.trim().lineSequence().first().take(80).ifEmpty { "Pictures" }

/** The word on the phone for an effort: `medium` is the normal one. */
fun effortWord(effort: String) = if (effort == "medium") "normal" else effort

val MODELS = listOf("sonnet", "opus")
val EFFORTS = listOf("low", "medium", "high")
const val MODEL = "sonnet"
const val EFFORT = "medium"

/**
 * [model] and [effort] go only when Anis changed them, [folder] and [account] only when there is one: an older laptop
 * does not know those fields.
 */
fun newChatFields(
    project: String?,
    place: String?,
    model: String,
    effort: String,
    text: String,
    folder: String? = null,
    account: String? = null,
) =
    linkedMapOf(
        "project" to project,
        "place" to place,
        "model" to model.takeIf { it != MODEL },
        "effort" to effort.takeIf { it != EFFORT },
        "text" to text.trim(),
        "pictures" to emptyList<String>(),
    ).apply<LinkedHashMap<String, Any?>> {
        if (folder != null) put("folder", folder)
        if (account != null) put("account", account)
    }

/** To the chat of a step. `pictures` is added by the outbox: an older laptop does not know the field. */
fun messageFields(project: String, step: String, text: String) =
    linkedMapOf<String, Any?>("project" to project, "step" to step, "text" to text.trim())

fun chatMessageFields(chat: String, text: String) =
    linkedMapOf("chat" to chat, "text" to text.trim(), "pictures" to emptyList<String>())

/** Model and effort as the chat will have them: a change that is on its way counts. */
fun talkModel(talk: Talk, taps: List<Tap>): Pair<String, String> {
    val change = taps.lastOrNull { it.action == "chat_model" && it.chat in talk.ids && it.waiting }
    return (change?.model ?: talk.model) to (change?.effort ?: talk.effort)
}

fun talkFile(vault: File, chat: String): File? =
    if (chat in setOf("", ".", "..") || '/' in chat) null else File(vault, "phone/free-chats/$chat.json")

/** Where the report of a chat is, as that of a step in [reportFolder]. */
fun talkReportFolder(vault: File, chat: String): File? =
    if (chat in setOf("", ".", "..") || '/' in chat) null else File(vault, "phone/chat-reports/$chat")

/** The line on the chat that opens it. */
fun reportText(at: OffsetDateTime, now: OffsetDateTime, zone: ZoneId): String = "report, ${atText(at, now, zone)}"

/** The name a folder is shown with: its last part. */
fun lastName(folder: String): String = folder.trimEnd('/').substringAfterLast('/')

/** The path for [typed], what stands after `~/` in the field; null: it names no folder under the home. */
fun typedFolder(typed: String): String? {
    val rest = typed.trim().removePrefix("~/").trimEnd('/')
    return if (rest.isEmpty() || rest.startsWith("/") || rest.startsWith("~")) null else "~/$rest"
}

/** Where a chat can start: a general folder, a project, or any folder of the PC. */
class Where(val project: String?, val place: String?, val name: String, val folder: String? = null) {
    val key = when {
        project != null -> "project:$project"
        folder != null -> "folder:$folder"
        else -> "place:$place"
    }
}

/** [folder] is the one chosen last, empty: none. A laptop that knows no folders gets none. */
fun wheres(state: State, folder: String = ""): List<Where> = state.places.map { Where(null, it, it) } +
    state.projects.filter { it.newChat }.map { Where(it.id, null, it.name) } +
    listOfNotNull(folder.takeIf { it.isNotEmpty() && state.folders != null }?.let { Where(null, null, lastName(it), it) })

/** The place of last time, else the first. */
fun whereOf(all: List<Where>, last: String): Where? = all.find { it.key == last } ?: all.firstOrNull()
