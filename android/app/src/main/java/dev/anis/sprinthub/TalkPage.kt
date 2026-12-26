package dev.anis.sprinthub

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import androidx.lifecycle.compose.LifecycleResumeEffect
import java.io.File
import java.time.OffsetDateTime
import java.time.ZoneId
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** A chat without a step: the messages and the field. [key]: the chat, or the tap that started it. */
@Composable
fun TalkPage(vault: File, key: String, state: State?, now: OffsetDateTime, files: List<Made>, modifier: Modifier = Modifier, onReport: () -> Unit = {}) {
    val phone = LocalPhone.current
    val talk = state?.let { talkOf(it.chats, key) }
    val file = remember(vault, talk?.chat) { talk?.let { talkFile(vault, it.chat) } }
    var change by remember { mutableIntStateOf(0) }
    var read by remember(file) { mutableStateOf<Chat?>(null) }
    var looked by remember(file) { mutableStateOf(false) }
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { change++ }
    val context = LocalContext.current
    // While he reads it here its answers do not ring, and the notification of one goes.
    LifecycleResumeEffect(talk?.chat) {
        talkOnScreen = talk?.chat
        if (talk != null) BellService.look(context)
        onPauseOrDispose { talkOnScreen = null }
    }
    file?.parentFile?.let { folder -> Watch(folder, change) { change++ } }
    LaunchedEffect(file, change, state) {
        // One that cannot be read just now leaves the last good one.
        read = withContext(Dispatchers.IO) { file?.let(::loadChat) ?: read?.takeIf { file?.isFile == true } }
        looked = true
    }
    val zone = ZoneId.systemDefault()
    val own = talkMessages(talk, key, read, phone.taps)
    val lines = withFiles(chatLines(read, own, now, zone), files.filter { it.of == talk?.chat })
    val shown = read?.messages?.mapNotNull { it.action }.orEmpty()
    LaunchedEffect(shown, phone.taps) {
        phone.taps.filter { it.isMessage && it.result == "done" && it.id in shown }.forEach { phone.dismiss(it.id) }
    }
    val opening = own.find { it.opensChat }
    val permits = rememberAsks(file, read?.asks, lines)
    val note = when {
        talk == null -> missingTalk(opening)
        talk.error != null -> talk.error
        talk.run == "asks" && permits.isEmpty() -> "Claude waits for a permission. Answer it on the laptop."
        read?.readable == false -> read?.why ?: "The laptop could not read this chat."
        lines.isEmpty() -> "This chat is not on this phone yet."
        else -> null
    }
    Column(modifier.fillMaxSize()) {
        // It stays in sight while the chat goes on under it.
        talk?.reportAt?.let { ReportRow(reportText(it, now, zone), onReport) }
        // Over the messages: the list is upside down, its "note" is above the oldest one.
        note?.takeIf { lines.isNotEmpty() }?.let { Words(it, Modifier.padding(14.dp, 8.dp), Ink.yellow, 14.sp) }
        val keys = permits.map { PERMIT + it.request }
        Messages(vault, lines, note.takeIf { lines.isEmpty() }, read?.cut == true, keys, Modifier.weight(1f), looked) { key ->
            permits.find { PERMIT + it.request == key }?.let { PermitCard(it, read?.asks?.contains(it) != true) }
        }
        FieldBar {
            if (talk == null) {
                if (opening?.waiting == true) {
                    Words("You can write more when the laptop has made this chat.", color = Ink.soft, size = 14.sp)
                }
                return@FieldBar
            }
            val stop = phone.taps.lastOrNull { it.action == "stop_chat" && it.chat in talk.ids }
            // A refused move has its own line, with the account.
            val own = setOf("permission", "move_chat")
            val refused = phone.taps.filter { it.chat in talk.ids && !it.isMessage && it.action !in own && it.result == "refused" }
            for (tap in refused) Words("Refused: ${tap.reason}", color = Ink.orange, size = 14.sp)
            if (refused.isNotEmpty()) Button("OK") { refused.forEach { phone.dismiss(it.id) } }
            if (stop?.waiting == true) Words("It stops when the laptop has your tap.", color = Ink.yellow, size = 14.sp)
            MoveBar(mover(talk))
            var stopping by rememberSaveable(talk.firstId) { mutableStateOf(false) }
            val works = talk.run != null && stop?.waiting != true && phone.link == Link.READY
            if (stopping && works) StopTalkSheet(talk.chat) { stopping = false }
            SendField("talk:${talk.firstId}", "Message", onStop = { stopping = true }.takeIf { works }) { text, pictures, sent ->
                phone.post("chat_message", chatMessageFields(talk.chat, text), pictures, sent)
            }
        }
    }
}

@Composable
private fun ReportRow(text: String, open: () -> Unit) = Row(
    Modifier
        .padding(10.dp, 8.dp, 10.dp, 0.dp)
        .fillMaxWidth()
        .panel()
        .clickable(onClickLabel = "Open the report", role = Role.Button, onClick = open)
        .heightIn(min = 48.dp)
        .padding(horizontal = 14.dp, vertical = 8.dp),
    Arrangement.spacedBy(9.dp),
    Alignment.CenterVertically,
) {
    Words("[=]", color = Ink.blue, size = 14.sp, bold = true, mono = true)
    Words(text, Modifier.weight(1f))
    Words(">", color = Ink.soft, size = 14.sp, mono = true)
}

/** The bar at the bottom of a page with a field: above the buttons of the phone and above the keyboard. */
@Composable
fun FieldBar(content: @Composable () -> Unit) =
    Column(Modifier.fillMaxWidth().bar().windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Bottom))) {
        Column(Modifier.roomIfAny(10.dp, 8.dp).fillMaxWidth(), Arrangement.spacedBy(8.dp)) { content() }
    }

/**
 * The message field with its text kept under [kept] until it is in the vault. [send] writes it and says which tap it
 * became; [onSent] gets that one.
 */
@Composable
fun SendField(
    kept: String,
    label: String,
    onStop: (() -> Unit)? = null,
    onSent: (Tap) -> Unit = {},
    send: (text: String, pictures: List<File>, sent: (Tap?) -> Unit) -> Unit,
) {
    val phone = LocalPhone.current
    if (phone.link == Link.NOTHING_TO_ANSWER) return
    linkText(phone.link)?.let {
        Words(it, color = Ink.yellow, size = 14.sp)
        Button("Pair this phone", onClick = phone.openPairing)
        return
    }
    var draft by remember(kept) { mutableStateOf(phone.draft(kept)) }
    var sending by remember(kept) { mutableStateOf<String?>(null) }
    val pics = LocalPics.current
    phone.problem?.let { Words(it, color = Ink.orange, size = 14.sp) }
    MessageField(draft, label, {
        draft = it.take(MOST_TEXT)
        phone.saveDraft(kept, draft)
    }, Modifier.panel(), onStop, pictures = kept) {
        val text = draft
        // A second tap before the file is written must not send it twice.
        val pictures = pics.of(kept)
        if ((text.isNotBlank() || pictures.isNotEmpty()) && text != sending) {
            sending = text
            send(text, pictures) { tap ->
                sending = null
                // Not written: the problem is above, and the text stays.
                if (tap != null) {
                    if (phone.draft(kept) == text) phone.saveDraft(kept, "")
                    if (draft == text) draft = ""
                    onSent(tap)
                }
            }
        }
    }
}

@Composable
private fun StopTalkSheet(chat: String, close: () -> Unit) {
    val phone = LocalPhone.current
    Sheet("Stop Claude?", close) {
        Words("Claude stops now. What it wrote stays, and you can go on later in the same chat.")
        Button("stop", main = true, color = Ink.red, mark = "[=]") {
            close()
            phone.send("stop_chat", linkedMapOf("chat" to chat))
        }
        Button("No", onClick = close)
    }
}

/** `...` on a chat: its model, its account, and stop. */
@Composable
fun TalkSheet(talk: Talk, close: () -> Unit) {
    val phone = LocalPhone.current
    val (model, effort) = talkModel(talk, phone.taps)
    Sheet(talk.title, close) {
        fun change(model: String, effort: String) =
            phone.send("chat_model", linkedMapOf("chat" to talk.chat, "model" to model, "effort" to effort))
        val refused = phone.taps.lastOrNull { it.action == "chat_model" && it.chat in talk.ids && it.result == "refused" }
        refused?.let { Words("Refused: ${it.reason}", color = Ink.orange, size = 14.sp) }
        when {
            phone.link != Link.READY -> Words("This phone only reads. Pair it to change the model.", color = Ink.yellow)
            talk.run != null -> Words("Model: $model, ${effortWord(effort)}. Change it when Claude is done.", color = Ink.soft)
            else -> {
                Words("Model, from the next message", color = Ink.soft, size = 13.sp, mono = true)
                Picks(MODELS, model, { it }) { change(it, effort) }
                Words("Effort", color = Ink.soft, size = 13.sp, mono = true)
                Picks(EFFORTS, effort, ::effortWord) { change(model, it) }
            }
        }
        AccountPick(mover(talk), close)
        if (talk.run != null && phone.link == Link.READY) {
            Button("stop Claude", color = Ink.red, mark = "[=]") {
                close()
                phone.send("stop_chat", linkedMapOf("chat" to talk.chat))
            }
        }
    }
}

/** One of a few, side by side. */
@Composable
fun Picks(all: List<String>, chosen: String, word: (String) -> String, onPick: (String) -> Unit) =
    Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(8.dp)) {
        for (one in all) {
            Button(
                word(one),
                // The longer word gets the more room: with a large font "normal" broke in two.
                Modifier.weight(word(one).length + 4f).semantics { selected = one == chosen },
                main = one == chosen,
            ) { if (one != chosen) onPick(one) }
        }
    }

@Composable
fun TalkRows(rows: List<TalkRow>, go: (String) -> Unit) = Rows {
    for (row in rows) {
        ItemRow(
            row.title,
            number = ">_",
            end = row.end,
            under = row.under,
            underColor = if (row.waits) Ink.yellow else Ink.soft,
            last = row === rows.last(),
        ) { go("$TALK:${row.key}") }
    }
}
