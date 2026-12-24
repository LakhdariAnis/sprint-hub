package dev.anis.sprinthub

import android.view.Gravity
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.graphics.drawscope.translate
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.graphics.takeOrElse
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.DialogProperties
import androidx.compose.ui.window.DialogWindowProvider

/** The terminal font: numbers, marks, names of buttons and commands. Long text keeps the phone's own. */
val Mono = FontFamily(Font(R.font.mono_regular), Font(R.font.mono_bold, FontWeight.SemiBold))

@Composable
fun Words(
    text: String,
    modifier: Modifier = Modifier,
    color: Color = Ink.text,
    size: TextUnit = 16.sp,
    bold: Boolean = false,
    align: TextAlign = TextAlign.Start,
    lines: Int = Int.MAX_VALUE,
    mono: Boolean = false,
) = BasicText(
    text,
    modifier,
    overflow = TextOverflow.Ellipsis,
    maxLines = lines,
    style = TextStyle(
        color = color,
        fontSize = size,
        lineHeight = size * 1.4f,
        fontWeight = if (bold) FontWeight.SemiBold else FontWeight.Normal,
        fontFamily = if (mono) Mono else null,
        textAlign = align,
    ),
)

/** The colour of the project on screen: headings, the page behind them, what Anis wrote. */
val LocalTint = compositionLocalOf { Color.Unspecified }

val Corner = RoundedCornerShape(4.dp)

/** A surface with a thin edge; [tint] is the edge of one that needs Anis. */
fun Modifier.panel(tint: Color? = null) = this
    .background(Ink.dark, Corner)
    .border(1.dp, tint?.let { lerp(Ink.dark, it, 0.6f) } ?: Ink.line, Corner)

@Composable
fun Card(modifier: Modifier = Modifier, tint: Color? = null, content: @Composable ColumnScope.() -> Unit) = Column(
    modifier.fillMaxWidth().panel(tint).padding(14.dp),
    Arrangement.spacedBy(10.dp),
    content = content,
)

/** What Claude asks: the label, the question in large, then the answers. */
@Composable
fun AskPanel(label: String, question: String, tint: Color = Ink.yellow, content: @Composable ColumnScope.() -> Unit) =
    Card(tint = tint) {
        Words(label, color = tint, size = 13.sp, mono = true)
        Words(question, size = 19.sp, bold = true)
        content()
    }

/** What stands on a button. Names of buttons are small letters; [asIs] keeps a text someone wrote. */
fun buttonText(text: String, mark: String?, asIs: Boolean): String {
    // "OK" stays "OK".
    val name = if (asIs || text.getOrNull(1)?.isUpperCase() == true) text else text.replaceFirstChar { it.lowercase() }
    return if (mark != null) "$mark $name" else "[\u00A0$name\u00A0]"
}

/** [color] says what it does; [main] fills it, one per place. A screen reader says only [say]. */
@Composable
fun Button(
    text: String,
    modifier: Modifier = Modifier,
    main: Boolean = false,
    color: Color = if (main) Ink.yellow else Ink.text,
    mark: String? = null,
    asIs: Boolean = false,
    say: String = text,
    onClick: () -> Unit,
) = Box(
    modifier
        .fillMaxWidth()
        .heightIn(min = 48.dp)
        .clip(Corner)
        .background(if (main) color else Ink.text.copy(alpha = 0.09f))
        .clickable(role = Role.Button, onClick = onClick)
        .padding(horizontal = 6.dp, vertical = 8.dp),
    Alignment.Center,
) {
    Words(
        buttonText(text, mark, asIs),
        Modifier.clearAndSetSemantics { contentDescription = say },
        if (main) Ink.on(color) else color,
        14.5.sp,
        bold = main,
        align = TextAlign.Center,
        mono = true,
    )
}

/** A word about the state, at the end of a row. */
@Composable
fun Chip(text: String, color: Color) = Words(text, color = color, size = 13.sp, mono = true)

/** One line of a panel. [mark] is read out, so an [end] that says the same is not. */
@Composable
fun ItemRow(
    title: String,
    mark: Mark? = null,
    number: String? = null,
    end: String? = null,
    endColor: Color = mark?.color ?: Ink.soft,
    under: String? = null,
    underColor: Color = Ink.soft,
    last: Boolean = false,
    /** A row that turns something on or off says `[x]` or `[ ]` at its end. */
    on: Boolean? = null,
    /** What a screen reader calls a row with [on]. */
    role: Role = Role.Switch,
    onClick: (() -> Unit)? = null,
) {
    val line = Ink.line
    Row(
        Modifier
            .fillMaxWidth()
            .then(
                when {
                    onClick == null -> Modifier
                    on == null -> Modifier.clickable(role = Role.Button, onClick = onClick)
                    else -> Modifier.toggleable(on, role = role) { onClick() }
                },
            )
            .semantics(mergeDescendants = true) {}
            .drawBehind { if (!last) drawRect(line, Offset(0f, size.height - 1.dp.toPx())) }
            .heightIn(min = 50.dp)
            .padding(vertical = 6.dp),
        Arrangement.spacedBy(9.dp),
        Alignment.CenterVertically,
    ) {
        if (mark != null) MarkText(mark)
        if (number != null) Words(number, color = Ink.soft, size = 13.sp, mono = true)
        Column(Modifier.weight(1f)) {
            Words(title)
            if (under != null) Words(under, color = underColor, size = 13.sp, mono = true)
        }
        if (on != null) Words(if (on) "[x]" else "[ ]", Modifier.clearAndSetSemantics {}, size = 14.sp, mono = true)
        if (end != null) {
            Words(
                end,
                if (end == mark?.words) Modifier.clearAndSetSemantics {} else Modifier,
                endColor,
                13.sp,
                mono = true,
            )
        }
    }
}

/** `── chats ─────`, with a [line] under it. */
@Composable
fun Headline(text: String, modifier: Modifier = Modifier, line: String? = null) {
    val color = LocalTint.current.takeOrElse { Ink.soft }
    Column(modifier.padding(top = 6.dp).semantics(mergeDescendants = true) { heading() }) {
        Row(horizontalArrangement = Arrangement.spacedBy(9.dp), verticalAlignment = Alignment.CenterVertically) {
            Words("──", Modifier.clearAndSetSemantics {}, color, 14.sp, mono = true)
            Words(
                buttonText(text, "", false).trim(),
                Modifier.clearAndSetSemantics { contentDescription = text },
                color,
                14.sp,
                bold = true,
                mono = true,
            )
            Box(Modifier.weight(1f).height(1.dp).background(color))
        }
        if (line != null) Words(line, color = Ink.soft, size = 13.sp, mono = true)
    }
}

/** Signs for what has no room for a word, drawn in lines on 24 by 24. */
enum class Sign(path: String) {
    BACK("M15 5l-7 7 7 7"),
    CLOSE("M7 7l10 10M17 7L7 17"),
    SEND("M5 12h14M13 6l6 6-6 6"),
    STOP("M7 7h10v10H7z"),
    PLUS("M12 5v14M5 12h14"),
    REPORT("M7 3h7l4 4v14H7zM14 3v5h4M10 12h5M10 16h5"),
    BELL("M6 17h12M8 17v-7a4 4 0 0 1 8 0v7M12 4v2M11 20h2"),
    BELL_OFF("M6 17h12M8 17v-7a4 4 0 0 1 8 0v7M12 4v2M11 20h2M4 4l16 16"),
    SETTINGS("M4 7h9M17 7h3M4 17h3M11 17h9M13 4v6M7 14v6"),
    ;

    val path: Path by lazy { PathParser().parsePathString(path).toPath() }
}

@Composable
fun SignButton(sign: Sign, words: String, modifier: Modifier = Modifier, color: Color = Ink.text, onClick: () -> Unit) = Box(
    modifier
        .size(48.dp)
        .clip(Corner)
        .clickable(role = Role.Button, onClick = onClick)
        .semantics { contentDescription = words }
        .drawBehind {
            val side = 21.dp.toPx()
            translate((size.width - side) / 2, (size.height - side) / 2) {
                scale(side / 24, Offset.Zero) { drawPath(sign.path, color, style = Stroke(1.9f, cap = StrokeCap.Square)) }
            }
        },
)

/** The field of a chat: `> message` and a sign to send it. */
@Composable
fun MessageField(
    text: String,
    label: String,
    onChange: (String) -> Unit,
    modifier: Modifier = Modifier,
    /** With one, the sign that stops Claude stands before *Send*. */
    onStop: (() -> Unit)? = null,
    onSend: () -> Unit,
) = Row(modifier.fillMaxWidth().padding(start = 14.dp, end = 4.dp), verticalAlignment = Alignment.CenterVertically) {
    val tint = LocalTint.current.takeOrElse { Ink.accent }
    Words(">", Modifier.padding(end = 9.dp).clearAndSetSemantics {}, tint, 14.sp, bold = true, mono = true)
    BasicTextField(
        text,
        onChange,
        Modifier.weight(1f).semantics { contentDescription = label },
        textStyle = TextStyle(color = Ink.text, fontSize = 16.sp),
        cursorBrush = SolidColor(tint),
        maxLines = 6,
        keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences),
        decorationBox = { field ->
            Box(Modifier.heightIn(min = 56.dp).padding(vertical = 8.dp), Alignment.CenterStart) {
                if (text.isEmpty()) Words(label, Modifier.clearAndSetSemantics {}, Ink.soft)
                field()
            }
        },
    )
    if (onStop != null) SignButton(Sign.STOP, "Stop Claude", color = Ink.red, onClick = onStop)
    // Nothing to send yet: it is grey.
    SignButton(Sign.SEND, "Send", color = if (text.isBlank()) Ink.soft else tint, onClick = onSend)
}

/** A small question from below. Back, the sign and a tap beside it close it. */
@Composable
fun Sheet(title: String, onClose: () -> Unit, content: @Composable ColumnScope.() -> Unit) =
    Over(onClose, DialogProperties(usePlatformDefaultWidth = false)) {
        (LocalView.current.parent as DialogWindowProvider).window.setGravity(Gravity.BOTTOM)
        Card(Modifier.padding(10.dp).verticalScroll(rememberScrollState())) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Words(title, Modifier.weight(1f).semantics { heading() }, size = 19.sp, bold = true)
                SignButton(Sign.CLOSE, "Close", onClick = onClose)
            }
            content()
        }
    }

/** Says what just happened, over the bottom bar. A screen reader says it by itself. */
@Composable
fun Toast(text: String, modifier: Modifier = Modifier, onUndo: () -> Unit) = Row(
    modifier.fillMaxWidth().background(Ink.text, Corner).padding(start = 14.dp, end = 6.dp),
    verticalAlignment = Alignment.CenterVertically,
) {
    Words(
        text,
        Modifier.weight(1f).padding(vertical = 8.dp).semantics { liveRegion = LiveRegionMode.Polite },
        Ink.on(Ink.text),
        15.sp,
    )
    Box(
        Modifier.heightIn(min = 48.dp).clip(Corner).clickable(role = Role.Button, onClick = onUndo).padding(horizontal = 12.dp),
        Alignment.Center,
    ) {
        Words("Undo", color = Ink.on(Ink.text), size = 14.sp, bold = true, mono = true)
    }
}
