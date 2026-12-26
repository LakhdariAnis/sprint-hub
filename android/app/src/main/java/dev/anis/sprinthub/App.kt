package dev.anis.sprinthub

import android.animation.ValueAnimator
import androidx.activity.compose.PredictiveBackHandler
import androidx.compose.animation.core.Animatable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.CompositingStrategy
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.LocalAccessibilityManager
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.io.File
import java.time.OffsetDateTime
import java.time.ZoneId
import kotlin.coroutines.cancellation.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

@Composable
fun App(
    allowed: Boolean,
    seen: Seen,
    now: OffsetDateTime,
    folder: String,
    pickProblem: Boolean,
    onAllow: () -> Unit,
    onPick: () -> Unit,
    phone: Phone,
    /** As kept on the phone; [onTabs] keeps new ones. */
    tabs: Tabs,
    onTabs: (Tabs) -> Unit,
    onPair: (String) -> String?,
    follow: Boolean,
    onFollow: (Boolean) -> Unit,
    /** Where a notification leads. It waits until the state has its project. */
    open: String? = null,
    onOpened: () -> Unit = {},
) {
    if (!allowed) {
        Frame({ Top("Sprint Hub", "One step before it can start") }, {}) { Welcome(folder, pickProblem, onAllow, onPick) }
        return
    }
    val state = seen.state
    val projects = state?.projects.orEmpty()
    val shown = remember(tabs, state) { tabs.shown(projects) }
    // Where Anis has been, see [places].
    val scope = rememberCoroutineScope()
    var been by rememberSaveable { mutableStateOf(emptyList<String>()) }
    val places = places(been, shown)
    fun show(next: List<String>) {
        been = next
        projectOf(next)?.let { if (it != tabs.current || it !in tabs.open) onTabs(tabs.opened(it)) }
    }
    fun go(place: String) = show(places.goTo(place))
    fun back() = show(places.dropLast(1))
    val place = places.last()
    // The way the page came, worked out once for each new list of places.
    val before = remember { mutableListOf<String>() }
    val way = remember(places) {
        pageWay(before, places, shown.open).also {
            before.clear()
            before.addAll(places)
        }
    }
    // How far Android's back gesture has come: the page goes with the finger.
    val drag = remember { Animatable(0f) }
    PredictiveBackHandler(places.size > 1) { progress ->
        try {
            progress.collect { if (ValueAnimator.areAnimatorsEnabled()) drag.snapTo(it.progress) }
            back()
            drag.snapTo(0f)
        } catch (stopped: CancellationException) {
            // Let go: the page comes back. This coroutine is over, so another one moves it.
            scope.launch { drag.animateTo(0f, Motion.move(Motion.PAGE)) }
            throw stopped
        }
    }
    val page = place.substringBefore(':')
    // "<project>/<step>" of a chat, a report or a plan.
    val key = place.substringAfter(':', "").takeIf { '/' in it }
    // The chat without a step on screen, and the tap that started it while the laptop does not list it.
    val talkKey = place.substringAfter(':').takeIf { page == TALK || page == TALK_REPORT }
    val talk = talkKey?.let { talkOf(state?.chats.orEmpty(), it) }
    val opening = phone.taps.find { it.id == talkKey && it.opensChat }
    var talkMore by rememberSaveable(talkKey) { mutableStateOf(false) }
    var stepMore by rememberSaveable(key) { mutableStateOf(false) }
    val of = when {
        page == TALK || page == TALK_REPORT -> talk?.project ?: opening?.project?.ifEmpty { null }
        ':' in place -> place.substringAfter(':').substringBefore('/')
        else -> null
    }
    val project = remember(state, of) { projects.find { it.id == of } }
    // Null: the place is not about a step, or its step is approved.
    val step = remember(state, key) { project?.groups?.flatMap { it.steps }?.find { it.key == key } }
    // Null: not the report to read after a bulk run.
    val bulk = if (page == REPORT && step != null && project != null) {
        bulkRead(project, step, phone.taps) { other ->
            reportFolder(File(folder), other.project, other.step)?.let { File(it, "report.md").isFile } == true
        }
    } else {
        null
    }
    // The step a swipe to the left asked changes for: its report opens with the text field.
    var changesFor by rememberSaveable { mutableStateOf<String?>(null) }
    // Today or tomorrow. Null: Anis has not chosen, the clock does.
    var chosenDay by rememberSaveable { mutableStateOf<Int?>(null) }
    val dayOffset = chosenDay ?: opensOn(now)
    LaunchedEffect(open, state) {
        if (open == null || state == null) return@LaunchedEffect
        if (canOpen(open, projects, state.chats)) {
            if (open == DAY) chosenDay = null // the clock knows which day it asks about
            show(places.goFromBell(open))
        } else if (isOld(state.writtenAt, OffsetDateTime.now())) {
            return@LaunchedEffect // the copy from last time: the new state is on its way
        }
        onOpened()
    }
    // Each place keeps its own scroll position.
    val saved = rememberSaveableStateHolder()
    // A plan or a tick that is on its way is said at the top of its page.
    val unsent = page == DAY && phone.taps.any { it.waiting && (it.action == "plan" || it.action == "deadline") }
    // The list is of all projects: it keeps the colour of the tab it was opened from.
    val tint = if (page == LIST) projects.find { it.id == tabs.current } else project
    val color = tint?.let { projectColor(it.color) } ?: Color.Unspecified
    val needing = if (page == LIST) projects.count { needsHim(it, phone.taps, phone.link) } else 0
    val trouble = troubleLine(seen.trouble).takeIf { page == CHAT || page == TALK || page == REPORT || page == TALK_REPORT }
    val top = @Composable { Column {
        if (page == PROJECT) {
            TabBar(projects, shown, phone) { go(it) }
        } else {
            Top(
                when {
                    page == PAIR -> "Pair this phone"
                    page == DAY -> if (dayOffset == 0) "Today" else "Tomorrow"
                    page == LIST -> "Projects"
                    page == USAGE -> "Usage"
                    page == LAPTOP -> "Laptop"
                    page == SETTINGS -> "Settings"
                    page == NEW_CHAT -> "New chat"
                    page == NEW_PROJECT -> "New project"
                    page == TALK || page == TALK_REPORT -> talk?.title ?: opening?.text?.let(::chatTitle) ?: "Chat"
                    page == CHAT -> step?.title ?: "${project?.name ?: of} ${key?.substringAfter('/')}"
                    page == PLAN_OF_STEP -> step?.title ?: "${project?.name ?: of} ${key?.substringAfter('/')}"
                    step != null -> "${step.step} ${step.title}"
                    else -> "Report ${key?.substringAfter('/')}, ${project?.name ?: of}"
                },
                when {
                    trouble != null -> trouble
                    state == null -> "Nothing from the laptop yet"
                    // An old state is said before what is in it.
                    isOld(state.writtenAt, now) -> seenText(state.writtenAt, now)
                    page == CHAT && step != null -> "${step.step}, ${stepText(step)}"
                    page == TALK -> listOfNotNull(
                        project?.name ?: talk?.place ?: opening?.place ?: (talk?.folder ?: opening?.folder)?.let(::lastName)
                            ?: opening?.name,
                        if (talk == null) "waits for the laptop".takeIf { opening?.waiting == true } else talkState(talk),
                    ).joinToString(", ")
                    page == TALK_REPORT -> talk?.reportAt?.let { reportText(it, now, ZoneId.systemDefault()) } ?: "report"
                    page == PLAN_OF_STEP -> step?.let(::planLine).orEmpty()
                    step != null -> reportLine(step, project?.name)
                    unsent -> "Saved here, waiting for the laptop"
                    page == DAY -> dateText(now.toLocalDate().plusDays(dayOffset.toLong()))
                    page == LIST -> "${needText(needing)}. ${seenText(state.writtenAt, now)}"
                    else -> seenText(state.writtenAt, now)
                },
                warn = trouble != null || needing > 0 || state != null && (isOld(state.writtenAt, now) || unsent),
                project = project,
                onBack = ::back,
            ) {
                if (page == CHAT && step?.report != null) {
                    SignButton(Sign.REPORT, "Open the report") { go("$REPORT:${step.key}") }
                }
                val ring = LocalBells.current
                // A muted project has it on its own page.
                if (page == CHAT && step != null && ring.bells.on && step.project !in ring.bells.muted) {
                    val muted = step.key in ring.bells.muted
                    SignButton(
                        if (muted) Sign.BELL_OFF else Sign.BELL,
                        if (muted) "Notify about ${step.step} again" else "Mute ${step.step}",
                        color = if (muted) Ink.soft else Ink.text,
                    ) { ring.change(ring.bells.turned(step.key)) }
                }
                if (page == TALK && talk != null) SignButton(Sign.MORE, "More") { talkMore = true }
                // Only a step whose chat can move: it ran, and a laptop that says in which account.
                if (page == CHAT && step?.account != null && (step.state != "todo" || step.chat != null)) {
                    SignButton(Sign.MORE, "More") { stepMore = true }
                }
                if (page == LIST) SignButton(Sign.SETTINGS, "Settings") { go(SETTINGS) }
            }
        }
        ScreenStrip(state?.screen, now)
    } }
    if (talkMore && talk != null) {
        CompositionLocalProvider(LocalPhone provides phone, LocalTint provides color, LocalUsage provides state?.usage.orEmpty()) {
            TalkSheet(talk) { talkMore = false }
        }
    }
    if (stepMore && step != null) {
        CompositionLocalProvider(LocalPhone provides phone, LocalTint provides color, LocalUsage provides state?.usage.orEmpty()) {
            Sheet("${step.step} ${step.title}", { stepMore = false }) { AccountPick(mover(step)) { stepMore = false } }
        }
    }
    val screen = remember(phone, places) { phone.with { go(PAIR) } }
    val bottom = @Composable {
        // Those pages have their own bar, with a field.
        if (page != CHAT && page != TALK && page != NEW_CHAT && page != NEW_PROJECT) {
            // Two columns: the bar is there, over the buttons of the phone, also with nothing to put in it.
            Column(Modifier.fillMaxWidth().bar().bottomEdge()) { Column(Modifier.roomIfAny(10.dp, 8.dp).fillMaxWidth(), Arrangement.spacedBy(8.dp)) {
                state?.deadlines?.lastOrNull { deadlineKey(it) in phone.held }?.let {
                    Toast("Ticked: ${plain(it.text)}") { phone.undo(deadlineKey(it)) }
                }
                state?.projects?.forEach { out ->
                    val key = phone.held.find { it.startsWith("plan/") && it.endsWith("/${out.id}") }
                    if (key != null) Toast("${out.name} is out") { phone.undo(key) }
                }
                phone.taps.lastOrNull { it.action.startsWith("checked") && it.id in phone.held }?.let {
                    val what = if (it.step != null) it.step else "${it.steps.size} steps"
                    Toast("Checked $what") { phone.undo(it.id) }
                }
                if (page == PROJECT && project?.newChat == true) {
                    SendField(
                        "new:${project.id}",
                        "new chat in ${project.name}",
                        onSent = { go("$TALK:${it.id}") },
                    ) { text, pictures, sent ->
                        phone.post("new_chat", newChatFields(project.id, null, MODEL, EFFORT, text), pictures, sent)
                    }
                }
                if (page == LIST && state != null) {
                    val offset = opensOn(now)
                    val today = now.toLocalDate()
                    Words(planText(state, today.plusDays(offset.toLong()), today), color = Ink.soft, size = 13.sp, mono = true)
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        // The longer word gets the more room.
                        Button(if (offset == 0) "today" else "tomorrow", Modifier.weight(11f), mark = ">>", say = "Plan") {
                            go(DAY)
                        }
                        Button("chat", Modifier.weight(8f), mark = "+", say = "New chat") { go(NEW_CHAT) }
                        Button("project", Modifier.weight(10f), mark = "+", say = "New project") { go(NEW_PROJECT) }
                    }
                }
                if (page == PLAN_OF_STEP && step != null && project != null) {
                    project.groups.find { it.sprint == step.sprint }?.let { StartBar(project, it, step, now, told = true) }
                }
                if (page == REPORT && step != null) {
                    DecideBar(
                        step,
                        eachStep = project?.groups?.find { it.sprint == step.sprint }?.review == "step",
                        bulk = bulk,
                        askNow = changesFor == step.key,
                        onAsked = { changesFor = null },
                    ) {
                        // Back to where he was. Never past the first place.
                        if (places.size > 1) back()
                    }
                }
            } }
        }
    }
    CompositionLocalProvider(
        LocalPhone provides screen,
        LocalOpenChat provides { go("$CHAT:$it") },
        LocalTint provides color,
        LocalUsage provides state?.usage.orEmpty(),
    ) {
        ShareSheet(state, now, ::go)
        Frame(top, bottom) {
        val swipes = if (page != PROJECT) Modifier else Modifier.swipe { way -> beside(shown, way)?.let { go("$PROJECT:$it") } }
        val moved = Modifier
            .graphicsLayer {
                compositingStrategy = CompositingStrategy.ModulateAlpha
                translationX = drag.value * BACK_FAR.toPx()
                alpha = 1 - 0.6f * drag.value
            }
            .comesIn(place, x = PAGE_FAR * way, run = way != 0)
        Box(Modifier.windowInsetsPadding(sides).then(swipes).then(moved)) { saved.SaveableStateProvider(place) {
            when (page) {
                // Paired: back to where Anis was.
                PAIR -> PairPage { typed -> onPair(typed).also { if (it == null) back() } }
                CHAT -> ChatPage(
                    File(folder),
                    key.orEmpty(),
                    step,
                    state,
                    now,
                    seen.files.filter { it.of == key },
                )
                TALK -> TalkPage(File(folder), talkKey.orEmpty(), state, now, seen.files) {
                    talk?.let { go("$TALK_REPORT:${it.chat}") }
                }
                // Nothing to check or approve there.
                TALK_REPORT -> ReportPage(talkReportFolder(File(folder), talkKey.orEmpty()))
                // The new chat takes the place of this page: back goes to where he came from.
                NEW_CHAT -> NewChatPage(state, now, go = ::go, onSent = { show(places.dropLast(1).goTo("$TALK:${it.id}")) })
                // Back goes to the page of the new project, once the laptop has made it.
                NEW_PROJECT -> NewProjectPage(state, now, go = ::go, onSent = {
                    show(listOf("$PROJECT:${folderName(it.name.orEmpty())}", "$TALK:${it.id}"))
                })
                REPORT -> ReportPage(
                    reportFolder(File(folder), of.orEmpty(), key.orEmpty().substringAfter('/')),
                    none = step != null && step.report == null,
                    step = step,
                    below = {
                        if (step != null && state != null) TestPanel(step, state.screen, state.writtenAt, now)
                        val files = seen.files.filter { it.of == key }
                        if (files.isNotEmpty()) {
                            Headline("Files to send")
                            MadeRows(File(folder), files)
                        }
                    },
                ) {
                    bulk?.let { BulkPart(it, ::go) }
                    earlyText(step)?.let { Words(it, color = Ink.yellow, bold = true) }
                    if (step?.chat != null) ChatButton(step.key)
                }
                PLAN_OF_STEP -> StepPage(seen, step, folder)
                DAY -> PlanPage(seen, now, folder, dayOffset) { chosenDay = it }
                LIST -> ListPage(seen, now, folder, ::go)
                LAPTOP -> LaptopPage(seen, now, folder)
                USAGE -> UsagePage(seen, now, folder) { place ->
                    // A step of another project opens its tab too; back comes here.
                    if (place.startsWith("$TALK:")) go(place) else show(places.goFromBell(place))
                }
                SETTINGS -> SettingsPage(seen, now, folder, pickProblem, onPick, follow, onFollow) { go(USAGE) }
                else -> ProjectPage(seen, project, now, folder, pickProblem, onPick, onClose = {
                    been = emptyList() // else a project from before would come up, not the next tab
                    project?.let { onTabs(tabs.closed(it.id)) }
                }, ::go) {
                    changesFor = it
                    go("$REPORT:$it")
                }
            }
        } }
    } }
}

/** How far off a page comes from, and how far the back gesture takes it. */
private val PAGE_FAR = 32.dp
private val BACK_FAR = 96.dp

private val sides @Composable get() = WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal)

@Composable
private fun Modifier.bottomEdge() =
    windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal + WindowInsetsSides.Bottom))

@Composable
fun Top(
    title: String,
    line: String,
    warn: Boolean = false,
    project: Project? = null,
    onBack: (() -> Unit)? = null,
    end: @Composable () -> Unit = {},
) = Row(
    Modifier
        .fillMaxWidth()
        .padding(horizontal = 4.dp)
        .heightIn(min = 54.dp)
        .padding(horizontal = 6.dp, vertical = 5.dp),
    Arrangement.spacedBy(6.dp),
    Alignment.CenterVertically,
) {
    if (onBack != null) SignButton(Sign.BACK, "Back", onClick = onBack)
    if (project != null) Tag(project)
    Column(Modifier.weight(1f).padding(start = if (onBack == null) 10.dp else 5.dp)) {
        Words(title, Modifier.semantics { heading() }, bold = true, lines = 1)
        Words(line, color = if (warn) Ink.yellow else Ink.soft, size = 13.sp, lines = 2)
    }
    end()
}

@Composable
private fun Welcome(folder: String, pickProblem: Boolean, onAllow: () -> Unit, onPick: () -> Unit) = Column(
    Modifier
        .fillMaxSize()
        .verticalScroll(rememberScrollState())
        .bottomEdge()
        .padding(16.dp),
    Arrangement.spacedBy(14.dp),
) {
    Words("Syncthing brings your vault to this phone as a normal folder. To read it, this app needs “All files access”.")
    Words("The next screen is Android's own. Turn the switch on, then come back.")
    Words("The app has no internet permission: nothing it reads can leave the phone through it.", color = Ink.soft)
    Button("Open the setting", main = true, onClick = onAllow)
    Folder(folder, pickProblem, onPick)
}

@Composable
fun Folder(folder: String, problem: Boolean, onPick: () -> Unit) = Card {
    Column {
        Words("Vault folder", bold = true)
        Words(folder, color = Ink.soft, size = 14.sp)
    }
    if (problem) Words("That folder is not in the phone's own storage. Choose another one.", color = Ink.orange, size = 14.sp)
    Button("Change folder", onClick = onPick)
}

fun stateColor(state: String) = when (state) {
    "needs you" -> Ink.yellow
    "running" -> Ink.blue
    else -> Ink.soft
}
