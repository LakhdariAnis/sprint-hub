package dev.anis.sprinthub

import androidx.compose.animation.animateContentSize
import androidx.compose.animation.core.Animatable
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.Box
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.items
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.onClick
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.io.File
import java.time.OffsetDateTime
import java.time.ZoneId
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** Everything of one project. [project] null: none is open, or there is none. */
@Composable
fun ProjectPage(
    seen: Seen,
    project: Project?,
    now: OffsetDateTime,
    folder: String,
    pickProblem: Boolean,
    onPick: () -> Unit,
    onClose: () -> Unit,
    go: (String) -> Unit,
    /** The report of a step, with *Ask changes* open. */
    onChanges: (String) -> Unit,
) {
    val phone = LocalPhone.current
    val state = seen.state
    // Which sprints Anis opened or closed by hand.
    var opened by rememberSaveable(project?.id) { mutableStateOf(mapOf<String, Boolean>()) }
    var read by remember(folder, project?.id) { mutableStateOf<Result<List<Old>?>?>(null) }
    // A new state file comes with every change of the reports too.
    LaunchedEffect(folder, project?.id, seen) {
        read = Result.success(withContext(Dispatchers.IO) { loadOld(File(folder), project?.id.orEmpty()) })
    }
    Screen(seen, folder) {
        // Without a folder or a file, the way out is here too.
        if (seen.trouble == Trouble.NO_FOLDER || seen.trouble == Trouble.NO_FILE) {
            item(key = "folder") { Folder(folder, pickProblem, onPick) }
        }
        if (state == null) return@Screen
        if (isOld(state.writtenAt, now)) item(key = "old") { Warn(seenText(state.writtenAt, now)) }
        if (project == null) {
            item(key = "none") { NoProject(state.projects.isEmpty()) { go(LIST) } }
            return@Screen
        }
        items(strips(project, phone.taps, phone.link), key = { it.key }) { StripPanel(it, project, go) }
        project.mails?.let { item(key = "mails") { MailPanel(it) } }
        // Null: the reports are being read.
        val old = read?.getOrNull()
        if (read != null && old == null) {
            item(key = "broken") { Words("The old reports from the laptop cannot be read.", color = Ink.yellow) }
        }
        val panels = panels(project, old.orEmpty())
        items(panels, key = { "sprint ${it.sprint}" }) { panel ->
            val name = "${panel.sprint}"
            val open = opened[name] ?: (panel === panels.first() || opensByItself(panel, project, phone.taps))
            SprintPanel(project, panel, open, read != null, now, go, onChanges) { opened = opened + (name to !open) }
        }
        if (panels.isEmpty() && read != null && project.mails == null) {
            item(key = "no steps") { Words("No steps yet. New ones are written on the laptop.", color = Ink.soft) }
        }
        state.deadlines.find { it.project == project.id }?.let { due ->
            item(key = "due") {
                ItemRow(plain(due.text), number = "due", end = dueText(due.date, now.toLocalDate()), last = true) { go(DAY) }
            }
        }
        val talks = talkRows(state.chats, phone.taps, now, ZoneId.systemDefault()) { of, _ -> of == project.id }
        if (talks.isNotEmpty()) {
            heading("Chats")
            item(key = "chats") { TalkRows(talks, go) }
        }
        heading("More")
        item(key = "more") {
            Rows {
                val ring = LocalBells.current
                if (ring.bells.on && project.mails == null) {
                    ItemRow("Notifications", on = project.id !in ring.bells.muted) { ring.change(ring.bells.turned(project.id)) }
                }
                AccountRow(project)
                ItemRow("Close this tab", end = "work goes on", last = true, onClick = onClose)
            }
        }
    }
}

@Composable
fun Rows(content: @Composable () -> Unit) =
    Column(Modifier.fillMaxWidth().panel().padding(horizontal = 14.dp)) { content() }

/** A sprint that unfolds to its steps, with the buttons that start and stop them. */
@Composable
private fun SprintPanel(
    project: Project,
    panel: Panel,
    open: Boolean,
    read: Boolean,
    now: OffsetDateTime,
    go: (String) -> Unit,
    onChanges: (String) -> Unit,
    onFlip: () -> Unit,
    // It unfolds: the panel before the size, so its edge grows with it.
) = Column(Modifier.fillMaxWidth().panel().animateContentSize(Motion.move(Motion.PAGE)).padding(horizontal = 14.dp)) {
    val phone = LocalPhone.current
    val group = panel.group
    val title = group?.let(::groupTitle) ?: panel.sprint?.let { "Sprint $it" } ?: "No sprint"
    val end = panelEnd(panel, project, phone.taps)
    val words = listOfNotNull(title, panel.goal, end, group?.let(::groupText)).joinToString(", ")
    Row(
        Modifier
            .fillMaxWidth()
            .clickable(role = Role.Button, onClick = onFlip)
            .clearAndSetSemantics {
                contentDescription = words
                stateDescription = if (open) "open" else "closed"
                role = Role.Button
                heading()
                onClick { onFlip(); true }
            }
            .heightIn(min = 56.dp)
            .padding(vertical = 8.dp),
        Arrangement.spacedBy(11.dp),
        Alignment.CenterVertically,
    ) {
        Words(if (open) "[-]" else "[+]", color = Ink.soft, size = 14.sp, mono = true)
        Column(Modifier.weight(1f)) {
            Words(title, bold = open)
            panel.goal?.let { Words(plain(it), color = Ink.soft, size = 14.sp, lines = if (open) 3 else 1) }
        }
        Words(end, color = if (panel.time == When.NOW) Ink.text else Ink.soft, size = 13.sp, mono = true)
    }
    if (!open) return@Column
    Column(Modifier.padding(bottom = 10.dp), Arrangement.spacedBy(8.dp)) {
        if (group?.total != null) {
            Words(groupText(group).orEmpty(), Modifier.clearAndSetSemantics {}, Ink.soft, 13.sp, mono = true)
            SprintBar(group, "${project.id}/${group.sprint}")
        }
        Column {
            for (report in panel.old) {
                val last = report === panel.old.last() && group == null
                ItemRow(report.title, Mark.CHECKED, report.step, last = last) { go("$REPORT:${project.id}/${report.step}") }
            }
            if (group != null) StepRows(project, group, now, go, onChanges)
        }
        if (group == null && panel.old.isEmpty() && read && project.mails == null) {
            val none = if (panel.time == When.LATER) "No steps written yet." else "No report of this sprint is on the phone."
            Words(none, color = Ink.soft, size = 14.sp)
        }
        if (group != null) {
            val buttons = acts(project, group, phone.taps, phone.link, now)
            val note = if (group.starts) noBulkText(project, group) else null
            if (buttons.isNotEmpty() || note != null) ActButtons(project, group, buttons, note)
        }
    }
}

@Composable
private fun StepRows(
    project: Project,
    group: Group,
    now: OffsetDateTime,
    go: (String) -> Unit,
    onChanges: (String) -> Unit,
) {
    val phone = LocalPhone.current
    for (step in group.steps) {
        key(step.key) {
            // A finished step to read: right is checked, left asks changes. Both are buttons on its report too.
            val swipes = if (!toRead(step, phone.taps)) Modifier else {
                var moved by remember { mutableFloatStateOf(0f) }
                Modifier.swipe({ moved = it }) { way ->
                    val offer = choices(step, phone.link, phone.taps)
                    if (way > 0 && offer.checked) phone.check("checked", stepFields(step))
                    if (way < 0 && offer.changes) onChanges(step.key)
                }.graphicsLayer { translationX = moved }
            }
            val row = rowNow(project, group, step, phone.taps, now)
            // Another mark than the last time: the row flashes in its colour and the mark gives a small jump.
            val changed = remember(row.mark) { lastSeen.swap("row:${step.key}", row.mark).let { it != null && it != row.mark } }
            val hit = remember(row.mark) { Animatable(if (changed) 1f else 0f) }
            LaunchedEffect(hit) { hit.animateTo(0f, Motion.move(Motion.CHANGE, Motion.AFTER)) }
            val color = row.mark.color
            val flash = if (!changed) Modifier else Modifier.drawBehind { drawRect(color.copy(alpha = 0.42f * hit.value)) }
            Box(swipes.then(flash)) {
                ItemRow(
                    step.title,
                    row.mark,
                    step.step,
                    end = rowEnd(step, phone.taps).takeIf { row.mark == markOf(step) },
                    under = row.under,
                    last = step === group.steps.last(),
                    onClick = { go(placeOf(step)) },
                    markScale = if (changed) ({ 1 + 0.3f * hit.value }) else null,
                )
            }
        }
    }
}

/** Counts only: who wrote stays on the laptop. */
@Composable
private fun MailPanel(mails: Mails) = Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
    Headline("Mails")
    Rows {
        val counts = listOf("To check" to mails.check, "To send" to mails.send, "To answer" to mails.reply)
        for ((name, count) in counts) {
            ItemRow(
                name,
                end = if (count > 0) "$count" else "none",
                endColor = if (count > 0) Ink.yellow else Ink.soft,
                last = name == counts.last().first,
            )
        }
    }
    Words("Read, answer and send them on the laptop.", color = Ink.soft, size = 14.sp)
}

@Composable
private fun NoProject(none: Boolean, onList: () -> Unit) = Nothing(
    if (none) "No project yet" else "No project is open",
    if (none) "A project you make on the laptop shows up here." else "Closed projects are on the + page.",
) {
    if (!none) Button("All projects", onClick = onList)
}
