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
import androidx.compose.foundation.selection.selectable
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
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.io.File
import java.time.OffsetDateTime

enum class Tab(val title: String) {
    NOW("Now"),
    REVIEW("Review"),
    PLAN("Plan"),
    PROJECTS("Projects"),
}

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
    onPair: (String) -> String?,
) {
    if (!allowed) {
        Frame({ Top("Sprint Hub", "One step before it can start") }, {}) { Welcome(folder, pickProblem, onAllow, onPick) }
        return
    }
    // Where Anis has been, the place he is on last: a tab's name, or "project:<id>".
    var places by rememberSaveable { mutableStateOf(listOf(Tab.NOW.name)) }
    fun go(place: String) {
        places = places - place + place // once each, so the list stays short
    }
    BackHandler(places.size > 1) { places = places.dropLast(1) }
    val place = places.last()
    val id = place.substringAfter("project:", "").ifEmpty { null }
    // "report:<project>/<step>": the tab it was opened from stays lit.
    val report = place.substringAfter("report:", "").ifEmpty { null }
    // "chat:<project>/<step>": it takes the whole screen, the tabs go.
    val chat = place.substringAfter("chat:", "").ifEmpty { null }
    val under = places.last { !it.startsWith("report:") && !it.startsWith("chat:") && it != PAIR }
    val pairing = place == PAIR
    val tab = if (under.startsWith("project:")) Tab.PROJECTS else Tab.valueOf(under)
    val state = seen.state
    val of = id ?: (report ?: chat)?.substringBefore('/')
    val project = remember(state, of) { state?.projects?.find { it.id == of } }
    // Null: no report is open, or its step is approved.
    val step = remember(state, report, chat) {
        state?.projects?.flatMap { it.groups }?.flatMap { it.steps }?.find { it.key == (report ?: chat) }
    }
    // Each place keeps its own scroll position.
    val saved = rememberSaveableStateHolder()
    // A plan or a tick that is on its way is said at the top of the tab.
    val unsent = place == Tab.PLAN.name && phone.taps.any { it.waiting && (it.action == "plan" || it.action == "deadline") }
    val color = project?.let { projectColor(it.color) } ?: Color.Unspecified
    val top = @Composable { Top(
        when {
            pairing -> "Pair this phone"
            chat != null -> "${project?.name ?: chat.substringBefore('/')} ${chat.substringAfter('/')}"
            step != null -> "${step.step} ${step.title}"
            else -> report?.let { "Report ${it.substringAfter('/')}, ${it.substringBefore('/')}" } ?: project?.name?.takeIf { id != null } ?: tab.title
        },
        when {
            state == null -> "Nothing from the laptop yet"
            chat != null && step != null && !isOld(state.writtenAt, now) -> chatTopLine(step)
            step != null && !isOld(state.writtenAt, now) -> reportLine(step, project?.name)
            // An old list is said before what is in it.
            place == Tab.REVIEW.name && !isOld(state.writtenAt, now) -> reviewLine(toReview(state))
            unsent && !isOld(state.writtenAt, now) -> "Saved here, waiting for the laptop"
            else -> seenText(state.writtenAt, now)
        },
        warn = state != null && (isOld(state.writtenAt, now) || unsent),
        project = project?.takeIf { report != null || chat != null || id != null },
        onBack = if (Tab.entries.any { it.name == place }) null else ({ places = places.dropLast(1) }),
    ) }
    val open = { key: String -> go("report:$key") }
    val screen = remember(phone) { phone.with { go(PAIR) } }
    val bottom = @Composable {
        if (chat == null) {
            Column(Modifier.bottomEdge().padding(horizontal = 10.dp).padding(bottom = 8.dp), Arrangement.spacedBy(8.dp)) {
                state?.deadlines?.lastOrNull { deadlineKey(it) in phone.held }?.let {
                    Toast("Ticked: ${plain(it.text)}") { phone.undo(deadlineKey(it)) }
                }
                if (report != null && step != null) {
                    DecideBar(step, eachStep = project?.groups?.find { it.sprint == step.sprint }?.review == "step")
                }
                Tabs(tab) { go(it.name) }
            }
        }
    }
    CompositionLocalProvider(
        LocalPhone provides screen,
        LocalOpenChat provides { go("chat:$it") },
        LocalTint provides color,
    ) { Frame(top, bottom) {
        Box(Modifier.windowInsetsPadding(sides)) { saved.SaveableStateProvider(place) {
            when {
                // Paired: back to where Anis was.
                pairing -> PairPage { typed -> onPair(typed).also { if (it == null) places = places - PAIR } }
                chat != null -> ChatPage(
                    File(folder),
                    chat,
                    step,
                    now,
                    // With the keyboard open this is its height: the field stays above it.
                    Modifier.padding(LocalBars.current).windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Bottom)),
                )
                report != null -> ReportPage(
                    reportFolder(File(folder), report.substringBefore('/'), report.substringAfter('/')),
                    none = step != null && step.report == null,
                ) { if (step?.chat != null) ChatButton(step.key) }
                id != null -> ProjectPage(seen, project, now, folder, pickProblem, onPick, {}) {
                    if (it.startsWith(REPORT) || it.startsWith(CHAT)) go(it)
                }
                tab == Tab.NOW -> Now(seen, now, folder, pickProblem, onPick, open)
                tab == Tab.REVIEW -> Review(seen, folder, open)
                tab == Tab.PLAN -> PlanPage(seen, now, folder)
                else -> Projects(seen, folder, pickProblem, onPick) { go("project:$it") }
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
private fun Tabs(tab: Tab, onTab: (Tab) -> Unit) = Row(Modifier.fillMaxWidth().glass().padding(horizontal = 6.dp)) {
    for (each in Tab.entries) {
        val on = each == tab
        Box(
            Modifier.weight(1f).heightIn(min = 54.dp).selectable(on, role = Role.Tab) { onTab(each) },
            Alignment.Center,
        ) {
            Words(
                each.title.lowercase(),
                Modifier.clearAndSetSemantics { contentDescription = each.title },
                if (on) Ink.accent else Ink.soft,
                13.sp,
                bold = on,
                lines = 1,
                mono = true,
            )
        }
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

@Composable
private fun Projects(
    seen: Seen,
    folder: String,
    pickProblem: Boolean,
    onPick: () -> Unit,
    onOpen: (String) -> Unit,
) = Screen(seen, folder) {
    items(seen.state?.projects.orEmpty(), key = { it.id }) { ProjectCard(it) { onOpen(it.id) } }
    if (seen.trouble == null && seen.state?.projects?.isEmpty() == true) {
        item { Words("The laptop has no projects yet.", color = Ink.soft) }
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
