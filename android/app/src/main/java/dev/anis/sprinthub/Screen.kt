package dev.anis.sprinthub

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/** The frame of every list: what is wrong with the file comes first. */
@Composable
fun Screen(seen: Seen, folder: String, content: LazyListScope.() -> Unit) {
    val linked = linkText(LocalPhone.current.link) != null
    val problem = LocalPhone.current.problem
    LazyColumn(
        Modifier.fillMaxSize(),
        contentPadding = LocalBars.current.let {
            PaddingValues(14.dp, it.calculateTopPadding() + 14.dp, 14.dp, it.calculateBottomPadding() + 14.dp)
        },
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

fun LazyListScope.heading(text: String, line: String? = null, below: @Composable () -> Unit = {}) =
    item(key = "heading:$text") {
        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Headline(text, line = line)
            below()
        }
    }

/** `[   ]`: a page or a project with nothing on it. */
@Composable
fun Nothing(title: String, line: String, below: @Composable () -> Unit = {}) = Column(
    Modifier.fillMaxWidth().padding(12.dp, 56.dp),
    Arrangement.spacedBy(14.dp),
    Alignment.CenterHorizontally,
) {
    Words("[   ]", Modifier.clearAndSetSemantics {}, Ink.soft, 22.sp, mono = true)
    Words(title, size = 19.sp, bold = true, align = TextAlign.Center)
    Words(line, color = Ink.soft, align = TextAlign.Center)
    below()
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
        Words(line, color = Ink.soft, size = 13.sp, mono = true)
    }
    if (chip != null) Chip(chip, chipColor)
}
