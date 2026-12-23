package dev.anis.sprinthub

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.io.File
import java.time.OffsetDateTime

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
) {
    if (!allowed) {
        Frame({ Top("Sprint Hub", "One step before it can start") }, {}) { Welcome(folder, pickProblem, onAllow, onPick) }
        return
    }
    val state = seen.state
    val projects = state?.projects.orEmpty()
    val shown = remember(tabs, state) { tabs.shown(projects) }
    // Where Anis has been, see [places].
    var been by rememberSaveable { mutableStateOf(emptyList<String>()) }
    val places = places(been, shown)
    fun show(next: List<String>) {
        been = next
        projectOf(next)?.let { if (it != tabs.current || it !in tabs.open) onTabs(tabs.opened(it)) }
    }
    fun go(place: String) = show(places.goTo(place))
    fun back() = show(places.dropLast(1))
    BackHandler(places.size > 1) { back() }
    val place = places.last()
    val page = place.substringBefore(':')
    // "<project>/<step>" of a chat, a report or a plan.
    val key = place.substringAfter(':', "").takeIf { '/' in it }
    val of = if (':' in place) place.substringAfter(':').substringBefore('/') else null
    val project = remember(state, of) { projects.find { it.id == of } }
    // Null: the place is not about a step, or its step is approved.
    val step = remember(state, key) { project?.groups?.flatMap { it.steps }?.find { it.key == key } }
    // Each place keeps its own scroll position.
    val saved = rememberSaveableStateHolder()
    // A plan or a tick that is on its way is said at the top of its page.
    val unsent = page == DAY && phone.taps.any { it.waiting && (it.action == "plan" || it.action == "deadline") }
    val color = project?.let { projectColor(it.color) } ?: Color.Unspecified
    val top = @Composable {
        if (page == PROJECT) {
            TabBar(projects, shown, phone) { go(it) }
        } else {
            Top(
                when {
                    page == PAIR -> "Pair this phone"
                    page == DAY -> "Plan"
                    page == LIST -> "Projects"
                    page == OLD_REPORTS -> "Old reports"
                    page == CHAT -> "${project?.name ?: of} ${key?.substringAfter('/')}"
                    step != null -> "${step.step} ${step.title}"
                    else -> "Report ${key?.substringAfter('/')}, ${project?.name ?: of}"
                },
                when {
                    state == null -> "Nothing from the laptop yet"
                    // An old state is said before what is in it.
                    isOld(state.writtenAt, now) -> seenText(state.writtenAt, now)
                    page == CHAT && step != null -> chatTopLine(step)
                    step != null -> reportLine(step, project?.name)
                    page == OLD_REPORTS -> project?.name.orEmpty()
                    unsent -> "Saved here, waiting for the laptop"
                    else -> seenText(state.writtenAt, now)
                },
                warn = state != null && (isOld(state.writtenAt, now) || unsent),
                project = project,
                onBack = ::back,
            )
        }
    }
    val screen = remember(phone, places) { phone.with { go(PAIR) } }
    val bottom = @Composable {
        if (page != CHAT) {
            Column(Modifier.bottomEdge().padding(horizontal = 10.dp).padding(bottom = 8.dp), Arrangement.spacedBy(8.dp)) {
                state?.deadlines?.lastOrNull { deadlineKey(it) in phone.held }?.let {
                    Toast("Ticked: ${plain(it.text)}") { phone.undo(deadlineKey(it)) }
                }
                if (page == REPORT && step != null) {
                    DecideBar(step, eachStep = project?.groups?.find { it.sprint == step.sprint }?.review == "step")
                }
            }
        }
    }
    CompositionLocalProvider(
        LocalPhone provides screen,
        LocalOpenChat provides { go("$CHAT:$it") },
        LocalTint provides color,
    ) { Frame(top, bottom) {
        Box(Modifier.windowInsetsPadding(sides)) { saved.SaveableStateProvider(place) {
            when (page) {
                // Paired: back to where Anis was.
                PAIR -> PairPage { typed -> onPair(typed).also { if (it == null) back() } }
                CHAT -> ChatPage(
                    File(folder),
                    key.orEmpty(),
                    step,
                    now,
                    // With the keyboard open this is its height: the field stays above it.
                    Modifier.padding(LocalBars.current).windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Bottom)),
                )
                REPORT -> ReportPage(
                    reportFolder(File(folder), of.orEmpty(), key.orEmpty().substringAfter('/')),
                    none = step != null && step.report == null,
                ) { if (step?.chat != null) ChatButton(step.key) }
                PLAN_OF_STEP -> StepPage(seen, step, folder)
                OLD_REPORTS -> OldReports(seen, project, folder, ::go)
                DAY -> PlanPage(seen, now, folder)
                LIST -> Projects(seen, folder, pickProblem, onPick, ::go)
                else -> ProjectPage(seen, project, now, folder, pickProblem, onPick, onClose = {
                    been = emptyList() // else a project from before would come up, not the next tab
                    project?.let { onTabs(tabs.closed(it.id)) }
                }, ::go)
            }
        } }
    } }
}

private val sides @Composable get() = WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal)

@Composable
private fun Modifier.bottomEdge() =
    windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal + WindowInsetsSides.Bottom))

@Composable
private fun Top(
    title: String,
    line: String,
    warn: Boolean = false,
    project: Project? = null,
    onBack: (() -> Unit)? = null,
) = Row(
    Modifier
        .windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal + WindowInsetsSides.Top))
        .padding(horizontal = 10.dp)
        .fillMaxWidth()
        .glass()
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
}

@Composable
private fun Welcome(folder: String, pickProblem: Boolean, onAllow: () -> Unit, onPick: () -> Unit) = Column(
    Modifier
        .fillMaxSize()
        .verticalScroll(rememberScrollState())
        .padding(LocalBars.current)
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

/** Every project, and the way to the plan. */
@Composable
private fun Projects(
    seen: Seen,
    folder: String,
    pickProblem: Boolean,
    onPick: () -> Unit,
    go: (String) -> Unit,
) = Screen(seen, folder) {
    item(key = "plan") { Rows { ItemRow("Plan", end = "today and tomorrow", last = true) { go(DAY) } } }
    items(seen.state?.projects.orEmpty(), key = { "project:${it.id}" }) { ProjectCard(it) { go("$PROJECT:${it.id}") } }
    if (seen.trouble == null && seen.state?.projects?.isEmpty() == true) {
        item(key = "none") { Words("The laptop has no projects yet.", color = Ink.soft) }
    }
    item(key = "folder") { Folder(folder, pickProblem, onPick) }
    item(key = "paired") { Paired() }
}

@Composable
private fun Paired() {
    val phone = LocalPhone.current
    if (phone.link != Link.READY) return
    Card {
        Words("Paired with the laptop", bold = true)
        Button("Pair again", onClick = phone.openPairing)
    }
}

@Composable
private fun ProjectCard(project: Project, onClick: () -> Unit) = Card(
    Modifier.clip(Corner).clickable(role = Role.Button, onClick = onClick),
) {
    Head(project, project.name, leftText(project), project.state, stateColor(project.state))
    project.done?.let { Bar(it, projectColor(project.color)) }
}

fun stateColor(state: String) = when (state) {
    "needs you" -> Ink.yellow
    "running" -> Ink.blue
    else -> Ink.soft
}
