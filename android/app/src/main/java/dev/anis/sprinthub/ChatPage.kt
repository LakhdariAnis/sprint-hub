package dev.anis.sprinthub

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshots.Snapshot
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.graphics.takeOrElse
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.onClick
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import java.io.File
import java.time.OffsetDateTime
import java.time.format.DateTimeParseException
import java.time.ZoneId
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** Opens the chat of a step, by its key. */
val LocalOpenChat = staticCompositionLocalOf<(String) -> Unit> { {} }

@Composable
fun ChatButton(step: String, modifier: Modifier = Modifier, main: Boolean = false) {
    val open = LocalOpenChat.current
    Button("Open chat", modifier, main, if (main) Ink.blue else Ink.text, ">_") { open(step) }
}

/** The chat of one step: the checklist, the messages with the newest at the bottom, and the field. */
@Composable
fun ChatPage(vault: File, key: String, step: Step?, state: State?, now: OffsetDateTime, files: List<Made>, modifier: Modifier = Modifier) {
    val phone = LocalPhone.current
    val file = remember(vault, key) { chatFile(vault, key.substringBefore('/'), key.substringAfter('/')) }
    var change by remember { mutableIntStateOf(0) }
    // Null: not looked yet.
    var read by remember(file) { mutableStateOf<Pair<Chat?, Int>?>(null) }
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { change++ }
    file?.parentFile?.let { folder -> Watch(folder, change) { change++ } }
    LaunchedEffect(file, change) {
        // One that cannot be read just now leaves the last good one.
        read = withContext(Dispatchers.IO) { (file?.let(::loadChat) ?: read?.first?.takeIf { file?.isFile == true }) to change }
    }
    val chat = read?.first
    val lines = withFiles(chatLines(chat, ownMessages(chat, phone.taps, key), now, ZoneId.systemDefault()), files)
    // What the chat file shows needs no copy in the outbox any more.
    val shown = chat?.messages?.mapNotNull { it.action }.orEmpty()
    LaunchedEffect(shown, phone.taps) {
        phone.taps.filter { it.isMessage && it.result == "done" && it.id in shown }.forEach { phone.dismiss(it.id) }
    }
    Column(modifier.fillMaxSize()) {
        step?.let { Checklist(it) }
        val needs = state?.needs.orEmpty().filter { "${it.project}/${it.step}" == key }
        val note = read?.let {
            chatNote(step, it.first, file?.isFile == true, lines.isEmpty(), needs, now, ZoneId.systemDefault())
        }
        val project = state?.projects?.find { it.id == step?.project }
        val permits = rememberAsks(file, chat?.asks, lines)
        val asks = if (project != null && step != null) {
            // With the question itself under it, the line that only says so has nothing left to say.
            chatAsks(project, step.step, phone.taps, phone.link).filter { permits.isEmpty() || it !is Strip.Command }
        } else {
            emptyList()
        }
        val keys = asks.map { it.key } + permits.map { PERMIT + it.request }
        Messages(vault, lines, note, chat?.cut == true, keys, Modifier.weight(1f), read != null) { key ->
            asks.find { it.key == key }?.let { StripPanel(it, project!!, {}, here = step!!.step) }
            permits.find { PERMIT + it.request == key }?.let { PermitCard(it, chat?.asks?.contains(it) != true) }
        }
        val group = project?.groups?.find { it.sprint == step?.sprint }
        // The bar is there also with nothing to say: the list ends above the buttons of the phone. With the keyboard
        // open its room is the keyboard's: the field stays above it.
        Column(Modifier.fillMaxWidth().bar().windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Bottom))) {
            step?.let { SayBar(it, project, group, now) }
        }
    }
}

/** The field and *Send*; a phone that only reads says why instead. */
@Composable
private fun SayBar(step: Step, project: Project?, group: Group?, now: OffsetDateTime) {
    val phone = LocalPhone.current
    if (phone.link == Link.NOTHING_TO_ANSWER) return
    Column(
        Modifier.fillMaxWidth().padding(10.dp, 8.dp),
        Arrangement.spacedBy(8.dp),
    ) {
        if (linkText(phone.link) == null && project != null && group != null) StartBar(project, group, step, now)
        MoveBar(mover(step))
        var stopping by rememberSaveable(step.key) { mutableStateOf(false) }
        val stops = group != null && canStop(step, group, phone.taps, phone.link, now)
        if (stopping && stops) StopSheet(project!!, group!!, step.step) { stopping = false }
        if (linkText(phone.link) == null) saysAgain(step)?.let { Words(it, color = Ink.yellow, size = 14.sp) }
        SendField("msg:${step.key}", "Message to ${step.step}", onStop = { stopping = true }.takeIf { stops }) { text, pictures, sent ->
            phone.post("message", messageFields(step.project, step.step, text), pictures, sent)
        }
    }
}

fun saysAgain(step: Step): String? =
    if (step.state == "done" && step.run == null) "This step is finished. A message starts Claude again." else null

/** One message as the screen shows it; [state] is the line under one of Anis. */
class Line(val key: String, val said: Said, val state: String?, val tap: Tap? = null, /** Its name is `file`. */ val made: Made? = null)

/** What the chat file has, then what this phone sent and the file does not show yet. Oldest first. */
fun chatLines(chat: Chat?, own: List<Tap>, now: OffsetDateTime, zone: ZoneId): List<Line> {
    // A key stays the same when older messages drop out, so the list does not jump.
    val seen = mutableMapOf<String, Int>()
    var before = ""
    val there = chat?.messages.orEmpty().map { said ->
        // The last "work" line counts on: it is known by what stands before it.
        val name = if (said.from == "work") "work after $before" else "${said.from} ${said.at} ${said.text}"
        before = name
        val times = seen.merge(name, 1, Int::plus)
        val state = if (said.from == "me") gotText(said.at, now, zone) else said.at?.let { atText(it, now, zone) }
        Line("$name #$times", said, state)
    }
    return there + own.map { Line(it.id, Said("me", it.madeAt, it.text.orEmpty(), it.id, it.pictures), messageState(it, now, zone), it) }
}

/** Each file under the last message before it; one from before the messages that are here comes first. */
fun withFiles(lines: List<Line>, files: List<Made>): List<Line> {
    val out = lines.toMutableList()
    for (made in files.sortedBy { it.at.toInstant() }) {
        val after = out.indexOfLast { it.said.at?.isAfter(made.at) == false }
        out.add(after + 1, Line("file ${made.name}", Said("file", made.at, "", null), null, made = made))
    }
    return out
}

/**
 * What stands where the messages would: why there are none, never only "not here yet". [there]: the file is on the
 * phone. [needs]: what the step waits for, shown under it.
 */
fun chatNote(
    step: Step?,
    chat: Chat?,
    there: Boolean,
    empty: Boolean,
    needs: List<Need>,
    now: OffsetDateTime,
    zone: ZoneId,
): String? {
    if (step == null) return "This step is approved. Its chat is gone."
    if (chat?.readable == true) return "No messages yet.".takeIf { empty }
    if (needs.any { it.kind == "account" }) return "No chat yet. Claude cannot start, see below."
    if (chat != null) return chat.why ?: "The laptop could not read this chat."
    if (there) return "This phone cannot read the chat file. The next one from the laptop replaces it. If not, update this app."
    if (step.chat != null) {
        // A running step has no end, a finished one no start: either way the laptop has it since then.
        val since = step.startedAt ?: step.doneAt?.let(::momentOrNull)
        val has = since?.let { "The laptop has it since ${atText(it, now, zone)}" } ?: "The laptop has it"
        return "This chat is not on this phone. $has. Syncthing did not bring it here."
    }
    val started = step.startedAt?.let { " at ${atText(it, now, zone)}" }.orEmpty()
    return when {
        needs.any { it.kind == "permission" } -> "No chat yet. Claude waits for a permission. Answer it on the laptop."
        step.run == "gone" -> "No chat. Claude was stopped before it wrote anything down."
        step.run != null -> "No chat yet. Claude started$started and has written nothing down so far."
        step.state == "todo" -> "No chat yet. Claude did not start this step."
        else -> "The laptop has no chat for this step. A message starts Claude."
    }
}

@Composable
private fun Checklist(step: Step) {
    val tasks = step.checklist
    if (tasks.isEmpty()) return
    var open by rememberSaveable(step.key) { mutableStateOf(false) }
    Column(Modifier.padding(10.dp, 8.dp, 10.dp, 0.dp).fillMaxWidth().panel()) {
        Row(
            Modifier
                .fillMaxWidth()
                .heightIn(min = 48.dp)
                .clickable(role = Role.Button) { open = !open }
                // It names the task Claude is on, which the closed row has no room for.
                .clearAndSetSemantics {
                    role = Role.Button
                    contentDescription = checklistLine(step)
                    stateDescription = if (open) "open" else "closed"
                    onClick { open = !open; true }
                }
                .padding(horizontal = 14.dp, vertical = 8.dp),
            Arrangement.spacedBy(9.dp),
            Alignment.CenterVertically,
        ) {
            Words(if (open) "[-]" else "[+]", color = Ink.blue, size = 14.sp, bold = true, mono = true)
            Words("Checklist", Modifier.weight(1f))
            Words("${step.tasksDone} of ${step.tasks}", color = Ink.blue, size = 13.sp, mono = true)
        }
        if (open) {
            Column(
                Modifier.heightIn(max = 220.dp).verticalScroll(rememberScrollState()).padding(14.dp, 0.dp, 14.dp, 10.dp),
                Arrangement.spacedBy(4.dp),
            ) {
                for (task in tasks) {
                    Row(Modifier.semantics(mergeDescendants = true) {}, Arrangement.spacedBy(9.dp)) {
                        MarkText(
                            when (task.state) {
                                "done" -> Mark.CHECKED
                                "doing" -> Mark.RUNS
                                else -> Mark.WAITS
                            },
                        )
                        Words(task.text.replace("`", ""), color = if (task.state == "done") Ink.soft else Ink.text, size = 14.sp)
                    }
                }
            }
        }
    }
}

fun checklistLine(step: Step): String {
    val on = step.checklist.find { it.state == "doing" }?.let { ": ${it.text.replace("`", "")}" }.orEmpty()
    return "Checklist ${step.tasksDone} of ${step.tasks}$on"
}

private fun LazyListState.atBottom() = firstVisibleItemIndex == 0 && firstVisibleItemScrollOffset < 40

@Composable
fun Messages(
    vault: File,
    lines: List<Line>,
    note: String?,
    cut: Boolean,
    /** What waits for Anis, by key, under the messages; [ask] draws one. */
    asks: List<String>,
    modifier: Modifier,
    /** The chat file has been looked at: what is here now is not new. */
    loaded: Boolean,
    ask: @Composable (String) -> Unit,
) {
    // A message keeps its name when the laptop's line takes the place of the one this phone sent.
    val fresh = remember { Fresh() }
    // Before the list composes its new rows, which it does when it is measured.
    SideEffect { if (loaded) fresh.see(lines.map { it.said.action ?: it.key }) }
    // Upside down: item 0 is the newest, so the list opens at the bottom and the keyboard does not move it.
    val list = rememberLazyListState()
    val atBottom by remember { derivedStateOf { list.atBottom() } }
    val newest = lines.lastOrNull()
    // Asked before the list has moved for the new one: was Anis at the bottom?
    val follow = remember(newest?.key, asks) {
        Snapshot.withoutReadObservation { list.atBottom() } || (newest?.tap != null && newest.tap.result == null)
    }
    LaunchedEffect(newest?.key, asks) { if (follow) list.scrollToItem(0) }
    // A new question of Claude is what he came for, also when he read further up the last time.
    val permits = asks.filter { it.startsWith(PERMIT) }
    LaunchedEffect(permits) { if (permits.isNotEmpty()) list.scrollToItem(0) }
    val scope = rememberCoroutineScope()
    Box(modifier.fillMaxWidth()) {
        LazyColumn(
            Modifier.fillMaxSize(),
            list,
            PaddingValues(14.dp),
            reverseLayout = true,
            verticalArrangement = Arrangement.spacedBy(10.dp, Alignment.Top),
        ) {
            items(asks.asReversed(), key = { "ask $it" }) { ask(it) }
            items(lines.asReversed(), key = { it.key }) {
                val new = remember { fresh.take(it.said.action ?: it.key) }
                Box(Modifier.comesIn(Unit, y = 14.dp, time = Motion.MESSAGE, run = new)) { Bubble(vault, it) }
            }
            if (cut) item(key = "cut") { Words("Older messages are on the laptop.", color = Ink.soft, size = 13.sp) }
            if (note != null) item(key = "note") { Words(note, color = Ink.soft, size = 14.sp) }
        }
        if (!atBottom) {
            Box(
                Modifier
                    .align(Alignment.BottomCenter)
                    .padding(bottom = 8.dp)
                    .heightIn(min = 48.dp)
                    .clip(Corner)
                    .background(Ink.accent)
                    // Compose does not animate when Android's animations are off.
                    .clickable(role = Role.Button) { scope.launch { list.animateScrollToItem(0) } }
                    .padding(horizontal = 20.dp, vertical = 8.dp),
                Alignment.Center,
            ) {
                Words("↓ to the newest", color = Ink.on(Ink.accent), size = 14.sp, bold = true, mono = true)
            }
        }
    }
}

@Composable
private fun Bubble(vault: File, line: Line) = when (line.said.from) {
    "claude" -> Column(
        Modifier.fillMaxWidth(0.92f).panel().padding(12.dp),
        Arrangement.spacedBy(8.dp),
    ) {
        val blocks = remember(line.said.text) { chatBlocks(line.said.text) }
        SelectionContainer {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                for (block in blocks) Part(block, vault, 0)
            }
        }
        line.state?.let { Words(it, color = Ink.soft, size = 13.sp, mono = true) }
    }
    "me" -> Box(Modifier.fillMaxWidth().padding(start = 40.dp), Alignment.CenterEnd) {
        val tint = LocalTint.current.takeOrElse { Ink.accent }
        Column(
            Modifier.background(lerp(Ink.bg, tint, 0.24f), Corner).border(1.dp, lerp(Ink.bg, tint, 0.45f), Corner).padding(12.dp),
        ) {
            if (line.said.pictures > 0) Had(line.said)
            if (line.said.text.isNotEmpty()) SelectionContainer { Words(line.said.text) }
            val refused = line.tap?.result == "refused"
            line.state?.let {
                val color = when {
                    refused -> Ink.orange
                    line.tap?.waiting == true -> Ink.yellow
                    else -> Ink.soft
                }
                Words(it, color = color, size = 13.sp, mono = true)
            }
            if (refused) {
                val phone = LocalPhone.current
                Button("Remove", Modifier.padding(top = 8.dp)) { phone.dismiss(line.tap!!.id) }
            }
        }
    }
    "file" -> MadeRows(vault, listOf(line.made!!), Modifier.fillMaxWidth(0.92f))
    else -> Words("── ${line.said.text} ──", color = Ink.soft, size = 13.sp, mono = true)
}

/** The pictures of a message, while this phone has them; else how many. A tap shows one large. */
@Composable
private fun Had(said: Said) {
    val files = said.action?.let(LocalPics.current.sent).orEmpty()
    var large by remember { mutableStateOf<Int?>(null) }
    if (files.isEmpty()) {
        val count = if (said.pictures == 1) "1 picture" else "${said.pictures} pictures"
        Words(count, color = Ink.soft, size = 13.sp, mono = true)
    } else {
        Row(Modifier.padding(bottom = 6.dp), Arrangement.spacedBy(6.dp)) {
            files.forEachIndexed { n, file ->
                Thumb(file, "Picture ${n + 1}, open full screen", Modifier.weight(1f, fill = false)) { large = n }
            }
        }
    }
    // The ones of a message lie in one folder.
    val first = files.firstOrNull()
    large?.let { n -> first?.let { FullScreen(it.parentFile!!, files.map { file -> Shown(file.name, "") }, n, 0) { large = null } } }
}

/** As a report, but a picture named in a message is only its words: the chat has no files. */
fun chatBlocks(text: String): List<Block> = parseReport(text).map {
    when (it) {
        is Block.Picture -> Block.Para(listOf(Span(it.alt.ifEmpty { it.name })))
        is Block.Video -> Block.Para(listOf(Span(it.alt.ifEmpty { it.name })))
        else -> it
    }
}

private fun momentOrNull(text: String): OffsetDateTime? = try {
    OffsetDateTime.parse(text)
} catch (_: DateTimeParseException) {
    null
}
