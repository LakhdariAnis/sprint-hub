package dev.anis.sprinthub

import androidx.compose.foundation.layout.Arrangement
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
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.time.OffsetDateTime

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
        val first = project.groups.firstOrNull()
        if (project.mails == null) item(key = "sprint") { SprintHead(project, first) }
        items(strips(project, phone.taps, phone.link), key = { it.key }) { StripPanel(it, project, go) }
        project.mails?.let { item(key = "mails") { MailPanel(it) } }
        for (group in project.groups) {
            if (group !== first) heading(groupTitle(group), groupText(group)) { if (group.total != null) SprintBar(group) }
            item(key = "steps ${group.sprint}") { StepsPanel(project, group, now, go, onChanges) }
            val buttons = acts(project, group, phone.taps, phone.link, now)
            val note = if (group.starts) noBulkText(project, group) else null
            if (buttons.isNotEmpty() || note != null) {
                item(key = "acts ${group.sprint}") { ActButtons(project, group, buttons, note) }
            }
        }
        if (first == null && project.mails == null) {
            item(key = "no steps") { Words("No open step now. New ones are written on the laptop.", color = Ink.soft) }
        }
        state.deadlines.find { it.project == project.id }?.let { due ->
            item(key = "due") {
                ItemRow(plain(due.text), number = "due", end = dueText(due.date, now.toLocalDate()), last = true) { go(DAY) }
            }
        }
        heading("More")
        item(key = "more") {
            Rows {
                // Its reports can name companies: the laptop never sends them.
                if (project.mails == null) ItemRow("Old reports") { go("$OLD_REPORTS:${project.id}") }
                val ring = LocalBells.current
                if (ring.bells.on && project.mails == null) {
                    ItemRow("Notifications", on = project.id !in ring.bells.muted) { ring.change(ring.bells.turned(project.id)) }
                }
                ItemRow("Close this tab", end = "work goes on", last = true, onClick = onClose)
            }
        }
    }
}

@Composable
fun Rows(content: @Composable () -> Unit) =
    Column(Modifier.fillMaxWidth().panel().padding(horizontal = 14.dp)) { content() }

/** The sprint, what is left and the bar. A screen reader gets the numbers in words. */
@Composable
private fun SprintHead(project: Project, group: Group?) {
    val title = when {
        group != null -> groupTitle(group)
        project.sprint != null -> "Sprint ${project.sprint}"
        else -> "No sprint now"
    }
    // The hours are those of the current sprint.
    val left = project.hoursLeft?.takeIf { group == null || group.sprint == project.sprint }?.let(::hoursText)
    val words = listOfNotNull(title, group?.let(::groupText), left).joinToString(", ")
    Column(
        Modifier.padding(horizontal = 2.dp).clearAndSetSemantics {
            contentDescription = words
            heading()
        },
        Arrangement.spacedBy(6.dp),
    ) {
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
            Words(title, Modifier.weight(1f), size = 15.sp, bold = true, mono = true)
            if (left != null) Words(left, color = Ink.soft, size = 14.sp, mono = true)
        }
        if (group?.total != null) SprintBar(group)
    }
}

@Composable
private fun StepsPanel(
    project: Project,
    group: Group,
    now: OffsetDateTime,
    go: (String) -> Unit,
    onChanges: (String) -> Unit,
) = Rows {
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
            Box(swipes) {
                ItemRow(
                    step.title,
                    row.mark,
                    step.step,
                    end = rowEnd(step, phone.taps).takeIf { row.mark == markOf(step) },
                    under = row.under,
                    last = step === group.steps.last(),
                ) { go(placeOf(step)) }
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
