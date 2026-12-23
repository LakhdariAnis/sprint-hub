package dev.anis.sprinthub

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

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

@Composable
fun Card(modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) = Column(
    modifier
        .fillMaxWidth()
        .background(Ink.dark, RoundedCornerShape(14.dp))
        .border(1.dp, Ink.line, RoundedCornerShape(14.dp))
        .padding(14.dp),
    Arrangement.spacedBy(10.dp),
    content = content,
)

@Composable
fun Button(text: String, modifier: Modifier = Modifier, main: Boolean = false, onClick: () -> Unit) {
    val shape = RoundedCornerShape(10.dp)
    Box(
        modifier
            .fillMaxWidth()
            .heightIn(min = 48.dp)
            .clip(shape)
            .background(if (main) Ink.yellow else Ink.light)
            .border(1.dp, if (main) Ink.yellow else Ink.edge, shape)
            .clickable(role = Role.Button, onClick = onClick)
            .padding(horizontal = 12.dp, vertical = 8.dp),
        Alignment.Center,
    ) {
        Words(text, color = if (main) Ink.darker else Ink.text, size = 15.sp, bold = true, align = TextAlign.Center)
    }
}

@Composable
fun Chip(text: String, color: Color) = Words(
    text,
    Modifier
        .background(color.copy(alpha = 0.16f), RoundedCornerShape(20.dp))
        .padding(horizontal = 10.dp, vertical = 2.dp),
    color,
    13.sp,
)
