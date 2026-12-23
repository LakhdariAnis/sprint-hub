package dev.anis.sprinthub

import android.graphics.Color.TRANSPARENT
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/** Every part of the look on one page, in the theme it is started with. Only in the debug build. */
class PartsActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        Ink.palette = Palette.of(intent.getStringExtra("theme")) ?: Palette.FIRST
        val bars = if (Ink.palette.light) SystemBarStyle.light(TRANSPARENT, TRANSPARENT) else SystemBarStyle.dark(TRANSPARENT)
        enableEdgeToEdge(bars, bars)
        glassOn = intent.getStringExtra("glass") == "on"
        val sheet = intent.getStringExtra("show") == "sheet"
        setContent {
            CompositionLocalProvider(LocalTint provides projectColor("m")) {
                Frame({ TopBar() }, { BottomBar() }) { Parts() }
                if (sheet) {
                    Sheet("Approve sprint 3 of notes?", {}) {
                        Words("The laptop puts its 6 steps into the main version. It does not push.")
                        Button("Approve", main = true, color = Ink.green) {}
                        Button("Cancel") {}
                    }
                }
            }
        }
    }
}

private val icons = listOf(
    Triple("notes", "m", ".111111..|.1....11.|.1.11..1.|.1.....1.|.1.111.1.|.1.....1.|.1.111.1.|.1.....1.|.1111111."),
    Triple("demo", "b", "..1......|..111....|..1111...|..111111.|..1111111|..111111.|..1111...|..111....|..1......"),
    Triple("robot arm", "g", ".111.....|.1.1111..|.111..11.|..1....1.|..1...1.1|..1...1.1|..1......|.111.....|1111111.."),
    Triple("no icon", "o", null),
).map { (name, color, icon) ->
    Project(name, name, name.take(2), color, icon, "quiet", 3, 5.0, null, null, emptyList(), emptyList())
}

private fun step(id: String, title: String, state: String, run: String? = null, checked: Boolean = false, done: Int = 0) =
    Step("notes", id, title, 3, state, run, null, checked, done, 5, null, null, null, null, emptyList(), null)

private val sprint = Group(
    3, false, 7, 2, 1,
    listOf(
        step("300", "Set up the repo", "done", checked = true),
        step("301", "Choose the look", "done"),
        step("302", "Search the notes", "doing", run = "running", done = 3),
        step("303", "Parse the pictures", "changes"),
        step("304", "Export", "doing", run = "gone", done = 1),
        step("305", "Print a note", "todo"),
    ),
    "sprint", "main", null,
)

@Composable
private fun TopBar() = Row(
    Modifier.statusBarsPadding().padding(horizontal = 10.dp).fillMaxWidth().glass().padding(6.dp),
    Arrangement.spacedBy(6.dp),
    Alignment.CenterVertically,
) {
    SignButton(Sign.BACK, "Back") {}
    for (icon in icons) Tag(icon)
    Words("All parts", Modifier.padding(start = 5.dp), bold = true, lines = 1)
}

@Composable
private fun BottomBar() = Column(
    Modifier.navigationBarsPadding().padding(10.dp, 0.dp, 10.dp, 8.dp),
    Arrangement.spacedBy(8.dp),
) {
    var text by remember { mutableStateOf("") }
    Toast("Ticked: Show it in class") {}
    MessageField(text, "what next in notes?", { text = it }, Modifier.glass()) {}
}

@Composable
private fun Parts() = Column(
    Modifier.verticalScroll(rememberScrollState()).padding(LocalBars.current).padding(14.dp, 10.dp),
    Arrangement.spacedBy(12.dp),
) {
    Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween) {
        Words("Sprint 3", size = 15.sp, bold = true, mono = true)
        Words("5 h left", color = Ink.soft, size = 14.sp, mono = true)
    }
    SprintBar(sprint)
    AskPanel("? 302 asks you", "Should the search ignore upper and lower case?") {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button("Yes", Modifier.weight(1f), main = true, asIs = true) {}
            Button("No", Modifier.weight(1f), asIs = true) {}
        }
    }
    Column(Modifier.fillMaxWidth().panel().padding(horizontal = 14.dp)) {
        for (each in sprint.steps) {
            val mark = markOf(each)
            val end = if (mark == Mark.RUNS) "${each.tasksDone} of ${each.tasks}" else mark.words
            ItemRow(each.title, mark, each.step, end, last = each === sprint.steps.last()) {}
        }
    }
    Headline("Buttons")
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Button("Checked", Modifier.weight(1f), main = true, color = Ink.green, mark = "[x]") {}
        Button("Changes", Modifier.weight(1f), color = Ink.orange, mark = "[~]") {}
    }
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Button("Run 304 305", Modifier.weight(1f), color = Ink.blue, mark = ">") {}
        Button("Send again", Modifier.weight(1f)) {}
    }
    Headline("Chats", line = "one line under a heading")
    Card {
        Words("A panel with long text keeps the normal font, so that it reads well. Numbers and names of commands do not.")
        Bar(0.6f, projectColor("m"))
    }
}
