package dev.anis.sprinthub

import androidx.compose.foundation.background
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
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.time.OffsetDateTime

enum class Tab(val title: String, val comes: String) {
    NOW("Now", ""),
    REVIEW("Review", "The finished steps and their reports will be here."),
    PLAN("Plan", "The plan of today and tomorrow and the deadlines will be here."),
    PROJECTS("Projects", ""),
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
) = Column(Modifier.fillMaxSize().background(Ink.bg)) {
    if (!allowed) {
        Top("Sprint Hub", "One step before it can start")
        Welcome(folder, pickProblem, onAllow, onPick)
        return@Column
    }
    var tab by rememberSaveable { mutableStateOf(Tab.NOW) }
    val state = seen.state
    Top(
        tab.title,
        if (state == null) "Nothing from the laptop yet" else seenText(state.writtenAt, now),
        warn = state != null && isOld(state.writtenAt, now),
    )
    Box(Modifier.weight(1f).windowInsetsPadding(sides)) {
        when (tab) {
            Tab.NOW -> Now(seen, now, folder, pickProblem, onPick)
            Tab.PROJECTS -> Projects(seen, folder, pickProblem, onPick)
            else -> Words(tab.comes, Modifier.padding(16.dp), Ink.soft)
        }
    }
    Tabs(tab) { tab = it }
}

private val sides @Composable get() = WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal)

@Composable
private fun Top(title: String, line: String, warn: Boolean = false) = Column(
    Modifier
        .fillMaxWidth()
        .background(Ink.dark)
        .drawBehind { drawRect(Ink.line, topLeft = Offset(0f, size.height - 1.dp.toPx())) }
        .windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal + WindowInsetsSides.Top))
        .padding(16.dp, 14.dp, 16.dp, 12.dp),
) {
    Words(title, Modifier.semantics { heading() }, size = 20.sp, bold = true)
    Words(line, color = if (warn) Ink.yellow else Ink.soft, size = 13.sp)
}

@Composable
private fun Tabs(tab: Tab, onTab: (Tab) -> Unit) = Row(
    Modifier
        .fillMaxWidth()
        .background(Ink.dark)
        .drawBehind { drawRect(Ink.line, size = Size(size.width, 1.dp.toPx())) }
        .windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal + WindowInsetsSides.Bottom)),
) {
    for (each in Tab.entries) {
        val on = each == tab
        Box(
            Modifier
                .weight(1f)
                .heightIn(min = 52.dp)
                .selectable(on, role = Role.Tab) { onTab(each) }
                .drawBehind { if (on) drawRect(Ink.accent, size = Size(size.width, 3.dp.toPx())) },
            Alignment.Center,
        ) {
            Words(each.title, color = if (on) Ink.accent else Ink.soft, size = 13.sp, bold = on)
        }
    }
}

@Composable
private fun Welcome(folder: String, pickProblem: Boolean, onAllow: () -> Unit, onPick: () -> Unit) = Column(
    Modifier
        .fillMaxSize()
        .verticalScroll(rememberScrollState())
        .windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal + WindowInsetsSides.Bottom))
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
private fun Projects(seen: Seen, folder: String, pickProblem: Boolean, onPick: () -> Unit) = Screen(seen, folder) {
    items(seen.state?.projects.orEmpty(), key = { it.id }) { ProjectCard(it) }
    if (seen.trouble == null && seen.state?.projects?.isEmpty() == true) {
        item { Words("The laptop has no projects yet.", color = Ink.soft) }
    }
    item(key = "folder") { Folder(folder, pickProblem, onPick) }
}

@Composable
private fun ProjectCard(project: Project) = Card(Modifier.semantics(mergeDescendants = true) {}) {
    Head(
        project,
        project.name,
        leftText(project),
        project.state,
        when (project.state) {
            "needs you" -> Ink.orange
            "running" -> Ink.accent
            else -> Ink.soft
        },
    )
    project.done?.let { Bar(it, projectColor(project.color)) }
}
