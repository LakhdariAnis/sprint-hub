package dev.anis.sprinthub

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.time.Duration
import java.time.LocalDate
import java.time.OffsetDateTime

/** Under *Tomorrow*: how many projects the plan of [day] has, and the deadlines that are over. */
fun planText(state: State, day: LocalDate, today: LocalDate): String {
    val lanes = state.plan.find { it.date == day }?.lanes.orEmpty().size
    val late = state.deadlines.count { it.date < today }
    val planned = if (lanes == 0) "nothing planned" else count(lanes, "project")
    return planned + if (late == 0) "" else ", ${count(late, "deadline")} late"
}

/** In the order of the page. [RESTS]: nothing of it is open. */
enum class Busy { NEEDS, RUNS, QUIET, RESTS }

/** A project on the + page: its one [line], and since when the first thing waits. */
class Tile(val project: Project, val busy: Busy, val line: String, val since: OffsetDateTime? = null)

/** Those that need Anis first, the one Claude waits for longest on top, then those that run, then the others, as the laptop
 * has them. The line is what waits, else what runs, else what is left. */
fun tiles(projects: List<Project>, taps: List<Tap>, link: Link): List<Tile> {
    val lines = waiting(projects, taps, link)
    val tiles = projects.map { project ->
        val own = lines.filter { it.project == project.id }
        val wait = project.bulk.firstNotNullOfOrNull { it.wait }
        val runs = project.groups.flatMap { it.steps }.find { it.run != null && it.run != "gone" }
        val running = project.bulk.any { it.state == "running" }
        when {
            own.isNotEmpty() -> {
                val more = if (own.size > 1) ", ${own.size - 1} more" else ""
                Tile(project, Busy.NEEDS, own.first().text + more, own.first().since)
            }
            wait != null -> Tile(project, Busy.RUNS, waitLine(wait))
            runs != null -> Tile(project, Busy.RUNS, "${runs.step} running")
            running -> Tile(project, Busy.RUNS, "bulk run goes on")
            project.groups.isEmpty() && project.mails == null -> Tile(project, Busy.RESTS, leftText(project))
            else -> Tile(project, Busy.QUIET, leftText(project))
        }
    }
    val first = lines.map { it.project }.distinct()
    return tiles.sortedWith(compareBy<Tile> { it.busy }.thenBy { first.indexOf(it.project.id) })
}

/** On top of the page. */
fun needText(count: Int): String = when (count) {
    0 -> "nothing needs you"
    1 -> "1 project needs you"
    else -> "$count projects need you"
}

/** A tile for each project, two in a row. A tap opens it. */
@Composable
fun ListPage(seen: Seen, now: OffsetDateTime, folder: String, go: (String) -> Unit) {
    val phone = LocalPhone.current
    var resting by rememberSaveable { mutableStateOf(false) }
    Screen(seen, folder) {
        val state = seen.state ?: return@Screen
        val laptop: LazyListScope.() -> Unit = {
            item(key = "laptop") { LaptopTile(state.screen, now) { go(LAPTOP) } }
        }
        if (state.projects.isEmpty()) {
            item(key = "none") { Nothing("No project yet", "Make one here or on the laptop.") }
            laptop()
            return@Screen
        }
        if (state.usage.isNotEmpty() || state.resources != null) {
            item(key = "usage") { UsageLine(state.usage, newer(state.resources, seen.live), now) { go(USAGE) } }
        }
        val (rest, awake) = tiles(state.projects, phone.taps, phone.link).partition { it.busy == Busy.RESTS }
        items(awake.chunked(2), key = { it.first().project.id }) { pair ->
            Row(Modifier.height(IntrinsicSize.Max), Arrangement.spacedBy(10.dp)) {
                for (tile in pair) {
                    ProjectTile(tile, now, Modifier.weight(1f).fillMaxHeight()) { go("$PROJECT:${tile.project.id}") }
                }
                if (pair.size == 1) Spacer(Modifier.weight(1f))
            }
        }
        laptop()
        if (rest.isEmpty()) return@Screen
        item(key = "resting") {
            Row(
                Modifier
                    .fillMaxWidth()
                    .clickable(role = Role.Button) { resting = !resting }
                    .semantics(mergeDescendants = true) { stateDescription = if (resting) "open" else "closed" }
                    .heightIn(min = 48.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Words("${rest.size} resting", Modifier.weight(1f), Ink.soft)
                Words(if (resting) "[-]" else "[+]", Modifier.clearAndSetSemantics {}, Ink.soft, mono = true)
            }
        }
        if (!resting) return@Screen
        item(key = "rest") {
            Rows {
                for (tile in rest) {
                    Row(
                        Modifier
                            .fillMaxWidth()
                            .clickable(role = Role.Button) { go("$PROJECT:${tile.project.id}") }
                            .semantics(mergeDescendants = true) {}
                            .heightIn(min = 56.dp)
                            .padding(vertical = 8.dp),
                        Arrangement.spacedBy(11.dp),
                        Alignment.CenterVertically,
                    ) {
                        Tag(tile.project)
                        Column(Modifier.weight(1f)) {
                            Words(tile.project.name, lines = 2)
                            Words(tile.line, color = Ink.soft, size = 13.sp, mono = true)
                        }
                    }
                }
            }
        }
    }
}

/** To the apps of the laptop and its screen. */
@Composable
private fun LaptopTile(screen: Shared?, now: OffsetDateTime, onClick: () -> Unit) {
    val on = liveScreen(screen, now) != null
    Column(
        Modifier
            .fillMaxWidth()
            .clickable(role = Role.Button, onClick = onClick)
            .clip(Corner)
            .background(Ink.text.copy(alpha = 0.06f))
            .border(1.dp, (if (on) Ink.yellow else Ink.soft).copy(alpha = 0.45f), Corner)
            .semantics(mergeDescendants = true) {}
            .heightIn(min = 64.dp)
            .padding(12.dp),
    ) {
        Words("laptop", bold = true)
        Words(laptopLine(screen, now), color = if (on) Ink.yellow else Ink.soft, size = 13.sp, mono = true)
    }
}

@Composable
private fun ProjectTile(tile: Tile, now: OffsetDateTime, modifier: Modifier, onClick: () -> Unit) {
    val color = when (tile.busy) {
        Busy.NEEDS -> Ink.yellow
        Busy.RUNS -> Ink.blue
        else -> Ink.soft
    }
    Column(
        modifier
            .clickable(role = Role.Button, onClick = onClick)
            .clip(Corner)
            .background(Ink.text.copy(alpha = 0.06f))
            .border(1.dp, color.copy(alpha = 0.45f), Corner)
            .semantics(mergeDescendants = true) {}
            .heightIn(min = 128.dp)
            .padding(12.dp),
    ) {
        Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween) {
            Box {
                Tag(tile.project)
                if (tile.busy == Busy.NEEDS) Dot(Modifier.align(Alignment.TopEnd))
            }
            tile.since?.let {
                Words(span(Duration.between(it, now).coerceAtLeast(Duration.ZERO)), color = Ink.soft, size = 13.sp, mono = true)
            }
        }
        Words(tile.project.name, Modifier.padding(top = 12.dp), bold = true, lines = 2)
        Words(tile.line, color = color, size = 13.sp, mono = true, lines = 4)
    }
}
