package dev.anis.sprinthub

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.sizeIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.time.OffsetDateTime

/** The frame of every list: what is wrong with the file comes first. */
@Composable
fun Screen(seen: Seen, folder: String, content: LazyListScope.() -> Unit) {
    val linked = linkText(LocalPhone.current.link) != null
    val problem = LocalPhone.current.problem
    LazyColumn(
        Modifier.fillMaxSize(),
        contentPadding = PaddingValues(14.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        seen.trouble?.let {
            item(key = "trouble") { Card { Words(troubleText(it, folder), color = Ink.yellow, size = 15.sp) } }
        }
        // No item at all when there is nothing to say: an empty one still takes its space.
        if (linked) item(key = "pair") { PairCard() }
        problem?.let { item(key = "problem") { Card { Words(it, color = Ink.orange, size = 15.sp) } } }
        content()
    }
}

@Composable
fun Now(
    seen: Seen,
    now: OffsetDateTime,
    folder: String,
    pickProblem: Boolean,
    onPick: () -> Unit,
    onReport: (String) -> Unit,
) {
    val state = seen.state
    val lost = lostAnswers(LocalPhone.current.taps, state?.needs.orEmpty())
    val projects = remember(state) { state?.projects.orEmpty().associateBy { it.id } }
    Screen(seen, folder) {
        // Without a folder or a file, the way out is here too.
        if (seen.trouble == Trouble.NO_FOLDER || seen.trouble == Trouble.NO_FILE) {
            item(key = "folder") { Folder(folder, pickProblem, onPick) }
        }
        if (state == null) return@Screen
        heading("Needs you")
        if (lost.isNotEmpty()) item(key = "answers not taken") { Refused(lost) }
        if (state.needs.isEmpty()) item(key = "no needs") { Words("Nothing needs you.", color = Ink.soft) }
        items(state.needs, key = { "need:${it.key}" }) { NeedCard(it, projects[it.project], now, onReport) }
        heading("Running")
        if (state.running.isEmpty()) item(key = "no runs") { Words("Nothing runs.", color = Ink.soft) }
        items(state.running, key = { "run:${it.key}" }) { RunCard(it, projects[it.project], now) }
    }
}

fun LazyListScope.heading(text: String, line: String? = null) = item(key = "heading:$text") {
    Column(Modifier.semantics(mergeDescendants = true) { heading() }) {
        Words(text, size = 15.sp, bold = true)
        if (line != null) Words(line, color = Ink.soft, size = 14.sp)
    }
}

/** The coloured letters of a project. */
@Composable
fun Tag(project: Project?) = Box(
    Modifier
        .sizeIn(minWidth = 36.dp, minHeight = 36.dp)
        .background(projectColor(project?.color.orEmpty()), RoundedCornerShape(10.dp))
        .padding(horizontal = 4.dp)
        .clearAndSetSemantics {}, // the name follows
    Alignment.Center,
) {
    Words(project?.short ?: "?", color = Ink.darker, size = 15.sp, bold = true)
}

/** A tag, a title with a line under it, and a chip if there is one. */
@Composable
fun Head(project: Project?, title: String, line: String, chip: String? = null, chipColor: Color = Ink.soft) = Row(
    verticalAlignment = Alignment.CenterVertically,
    horizontalArrangement = Arrangement.spacedBy(10.dp),
) {
    Tag(project)
    Column(Modifier.weight(1f)) {
        Words(title, bold = true)
        Words(line, color = Ink.soft, size = 14.sp)
    }
    if (chip != null) Chip(chip, chipColor)
}

@Composable
fun Bar(part: Float, color: Color) =
    Box(Modifier.fillMaxWidth().height(6.dp).clip(RoundedCornerShape(3.dp)).background(Ink.line)) {
        Box(Modifier.fillMaxHeight().fillMaxWidth(part.coerceIn(0f, 1f)).background(color))
    }

@Composable
fun NeedCard(need: Need, project: Project?, now: OffsetDateTime, onReport: (String) -> Unit) {
    val open = need.report?.let { { onReport("${need.project}/${need.step}") } }
    Card(Modifier.opens(open)) {
        Head(project, needTitle(need, project?.name ?: need.project), agoText(need.since, now))
        Words(needText(need), size = 15.sp)
        need.question?.let { AnswerBox(it) }
        val waits = LocalPhone.current.taps.waitingFor(need.project, need.step, need.sprint)
        if (waits != null) Words(tapText(waits)!!, color = Ink.yellow, size = 14.sp)
        if (open != null) ReadIt() else if (need.chat) ChatButton("${need.project}/${need.step}")
    }
}

/** A card with a report is one button; the others are only read out as one. */
fun Modifier.opens(onClick: (() -> Unit)?): Modifier = if (onClick == null) {
    semantics(mergeDescendants = true) {}
} else {
    clip(RoundedCornerShape(14.dp)).clickable(role = Role.Button, onClick = onClick)
}

@Composable
fun ReadIt() = Words("Read the report ›", color = Ink.accent, size = 15.sp, bold = true)

@Composable
private fun RunCard(step: Step, project: Project?, now: OffsetDateTime) = Card(Modifier.semantics(mergeDescendants = true) {}) {
    Head(
        project,
        "${project?.name ?: step.project} ${step.step} ${step.title}",
        runningText(step, now),
        runChip(step.run.orEmpty()),
        if (step.run == "running") Ink.accent else Ink.orange,
    )
    if (step.tasks > 0) Bar(step.tasksDone.toFloat() / step.tasks, projectColor(project?.color.orEmpty()))
    if (step.chat != null) ChatButton(step.key, main = true)
}
