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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/** The colours of the mockup, dark only. */
object Ink {
    val bg = Color(0xFF2D353B)
    val dark = Color(0xFF21272C)
    val darker = Color(0xFF181D20)
    val light = Color(0xFF343F44)
    /** A message of Anis. */
    val mine = Color(0xFF3F5551)
    val line = Color(0xFF3D484D)
    val edge = Color(0xFF475258)
    val text = Color(0xFFD3C6AA)
    val soft = Color(0xFF9DA9A0)
    val accent = Color(0xFF7FBBB3)
    val orange = Color(0xFFE09D7F)
    val yellow = Color(0xFFDBBC7F)
}

/** The colour names of `state.json`, the same values as in web/src/theme.css. */
fun projectColor(name: String): Color = when (name) {
    "ac", "b" -> Ink.accent
    "r" -> Color(0xFFE67E80)
    "y" -> Ink.yellow
    "o" -> Ink.orange
    "g" -> Color(0xFFA7C080)
    "m" -> Color(0xFFD699B6)
    "c" -> Color(0xFF83C092)
    else -> Ink.soft
}

@Composable
fun Words(
    text: String,
    modifier: Modifier = Modifier,
    color: Color = Ink.text,
    size: TextUnit = 16.sp,
    bold: Boolean = false,
    align: TextAlign = TextAlign.Start,
    lines: Int = Int.MAX_VALUE,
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
