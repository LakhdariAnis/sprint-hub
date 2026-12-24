package dev.anis.sprinthub

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.style.TextDirection
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay

/** A question takes no answer before it stood there this long. */
private const val SETTLE_MILLIS = 700L

/** The key of a card in the list of a chat. */
const val PERMIT = "permit "

/**
 * The questions to draw: those that wait, or, when none does any more, the last ones seen while the chat was open, so
 * a card does not vanish under his finger without a word. Those are over once he writes again ([lines]): the card stands
 * under the newest message.
 */
@Composable
fun rememberAsks(of: Any?, waiting: List<Ask>?, lines: List<Line>): List<Ask> {
    val written = lines.count { it.said.from == "me" }
    var last by remember(of, written) { mutableStateOf(emptyList<Ask>()) }
    // Null: the chat is not read yet.
    val shown = waiting?.ifEmpty { last } ?: last
    SideEffect { last = shown }
    return shown
}

/** The whole command or edit, why, and the answers. [left]: it is not in the chat file any more. */
@Composable
fun PermitCard(ask: Ask, left: Boolean) {
    val phone = LocalPhone.current
    val tap = phone.taps.answerTo(ask)
    // The laptop says `done` some seconds before the question leaves the file: no buttons come back meanwhile.
    val gone = left || tap?.result == "done"
    val call = remember(ask.call) { ask.call?.let(::readCall) }
    val tint = if (gone) Ink.soft else Ink.yellow
    Card(tint = tint.takeIf { !gone }) {
        val title = when {
            gone -> "[x] ${goneText(tap)}"
            call != null -> "! ${permitTitle(call.tool)}"
            else -> "! waits for a permission"
        }
        Words(title, color = tint, size = 13.sp, mono = true)
        if (call != null) {
            CallText(call, soft = gone)
            Words("in ${call.folder}", color = Ink.soft, size = 13.sp, mono = true)
        }
        if (gone) return@Card
        // Claude's own words, beside what was read out of the call.
        ask.why?.let { Words(visible(it), color = Ink.soft, size = 15.sp) }
        if (ask.call == null || call == null) {
            Words(ask.laptop ?: "This phone cannot read the question. Answer it on the laptop.")
            return@Card
        }
        if (tap?.waiting == true) {
            val said = when (tap.text) {
                "deny" -> "no"
                "chat" -> "allow in this chat"
                else -> "allow once"
            }
            Words("Waiting for the laptop: $said", color = Ink.yellow, size = 14.sp)
            return@Card
        }
        if (tap?.result == "refused") Words("Refused: ${tap.reason}", color = Ink.orange, size = 14.sp)
        linkText(phone.link)?.let {
            Words(it, color = Ink.yellow, size = 14.sp)
            Button("Pair this phone", onClick = phone.openPairing)
            return@Card
        }
        if (phone.link != Link.READY) {
            Words("This phone only reads. Answer it on the laptop.", color = Ink.yellow, size = 14.sp)
            return@Card
        }
        phone.problem?.let { Words(it, color = Ink.orange, size = 14.sp) }
        // The next question can come up right under a finger that was meant for the one before.
        var settled by remember(ask) { mutableStateOf(false) }
        LaunchedEffect(ask) {
            delay(SETTLE_MILLIS)
            settled = true
        }
        fun send(answer: String) {
            if (settled) phone.send("permission", permissionFields(ask, ask.call, answer))
        }
        // Under each other, never side by side: a finger must not slip from no to yes.
        Column(Modifier.fillMaxWidth(), Arrangement.spacedBy(12.dp)) {
            val wide = Modifier.fillMaxWidth()
            Button("allow once", wide, main = true) { send("allow") }
            Button("no", wide) { send("deny") }
            if (ask.wide) {
                Button("allow every ${call.tool} in this whole chat", wide, color = Ink.soft, asIs = true) { send("chat") }
            }
        }
    }
}

/** In the terminal font with no ligatures, so `--` and `->` look like what runs. A long one scrolls inside. */
@Composable
private fun CallText(call: Call, soft: Boolean) {
    val scroll = rememberScrollState()
    val height = with(LocalDensity.current) { LocalWindowInfo.current.containerSize.height.toDp() }
    val text = buildAnnotatedString {
        call.lines.forEachIndexed { n, line ->
            if (n > 0) append('\n')
            val color = when (line.sign) {
                '-' -> Ink.red
                '+' -> Ink.green
                else -> Ink.text
            }
            withStyle(SpanStyle(color = if (soft) Ink.soft else color)) { append(line.text) }
        }
    }
    Box(
        Modifier.fillMaxWidth().clip(Corner).background(Ink.darker).heightIn(max = height * 0.35f)
            .verticalScroll(scroll).padding(12.dp, 10.dp),
    ) {
        SelectionContainer {
            BasicText(
                text,
                style = TextStyle(
                    fontFamily = Mono,
                    fontSize = 14.sp,
                    lineHeight = 21.sp,
                    fontFeatureSettings = "liga 0, clig 0, calt 0",
                    textDirection = TextDirection.Ltr,
                ),
            )
        }
    }
    // Blank lines can push the rest out of sight: say that there is more.
    if (scroll.canScrollForward && scroll.maxValue != Int.MAX_VALUE) {
        Words("↓ more below, scroll in it", color = Ink.yellow, size = 13.sp, mono = true)
    }
}
