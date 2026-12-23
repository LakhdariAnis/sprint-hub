package dev.anis.sprinthub

import androidx.compose.foundation.ScrollState
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp

/** The open projects, and + for all of them. */
@Composable
fun TabBar(projects: List<Project>, tabs: Tabs, phone: Phone, go: (String) -> Unit) = Row(
    Modifier
        .windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal + WindowInsetsSides.Top))
        .padding(horizontal = 10.dp)
        .fillMaxWidth()
        .glass()
        .heightIn(min = 54.dp)
        .padding(horizontal = 3.dp),
    verticalAlignment = Alignment.CenterVertically,
) {
    val open = tabs.open.mapNotNull { id -> projects.find { it.id == id } }
    if (open.isEmpty()) {
        Words("Sprint Hub", Modifier.weight(1f).padding(start = 13.dp), bold = true)
    } else {
        val scroll = rememberScrollState()
        Row(Modifier.weight(1f).fading(scroll).horizontalScroll(scroll)) {
            for (project in open) {
                val on = project.id == tabs.current
                ProjectTab(project, on, !on && needsHim(project, phone.taps, phone.link)) { go("$PROJECT:${project.id}") }
            }
        }
    }
    val closed = projects.any { it.id !in tabs.open && needsHim(it, phone.taps, phone.link) }
    Box {
        SignButton(Sign.PLUS, if (closed) "All projects, a closed one needs you" else "All projects") { go(LIST) }
        if (closed) Dot(Modifier.align(Alignment.TopEnd).padding(top = 7.dp, end = 6.dp))
    }
}

/** Where tabs go on beyond the edge they fade out. */
private fun Modifier.fading(scroll: ScrollState) = drawWithContent {
    drawContent()
    val wide = Size(28.dp.toPx(), size.height)
    val clear = Ink.dark.copy(alpha = 0f)
    if (scroll.canScrollBackward) drawRect(Brush.horizontalGradient(listOf(Ink.dark, clear), 0f, wide.width), size = wide)
    if (scroll.canScrollForward) {
        val from = size.width - wide.width
        drawRect(Brush.horizontalGradient(listOf(clear, Ink.dark), from, size.width), Offset(from, 0f), wide)
    }
}

@Composable
private fun ProjectTab(project: Project, on: Boolean, dot: Boolean, onClick: () -> Unit) {
    val color = projectColor(project.color)
    val view = remember { BringIntoViewRequester() }
    if (on) LaunchedEffect(project.id) { view.bringIntoView() }
    Box(
        Modifier
            .bringIntoViewRequester(view)
            .selectable(on, role = Role.Tab, onClick = onClick)
            .semantics { contentDescription = if (dot) "${project.name}, needs you" else project.name }
            .heightIn(min = 54.dp)
            .padding(horizontal = 3.dp),
        Alignment.Center,
    ) {
        Row(
            Modifier
                .heightIn(min = 42.dp)
                .widthIn(min = 42.dp)
                .background(if (on) color else color.copy(alpha = 0.17f), Corner)
                .padding(horizontal = if (on) 10.dp else 0.dp),
            Arrangement.spacedBy(8.dp, Alignment.CenterHorizontally),
            Alignment.CenterVertically,
        ) {
            Icon(project, if (on) Ink.on(color) else color)
            // A long name leaves room for the next tab.
            if (on) Words(project.name, Modifier.widthIn(max = 170.dp).clearAndSetSemantics {}, Ink.on(color), bold = true, lines = 1)
        }
        if (dot) Dot(Modifier.align(Alignment.TopEnd).padding(top = 3.dp))
    }
}

@Composable
private fun Dot(modifier: Modifier) {
    val shape = RoundedCornerShape(3.dp)
    Box(modifier.size(11.dp).background(Ink.yellow, shape).border(2.dp, Ink.dark, shape))
}
