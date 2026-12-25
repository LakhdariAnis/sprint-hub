package dev.anis.sprinthub

import java.io.File
import java.net.URLDecoder

/** The part of markdown that step reports use. What it does not know stays as it is written. */
sealed interface Block {
    data class Heading(val level: Int, val text: List<Span>) : Block
    data class Para(val text: List<Span>) : Block
    data class Item(val marker: String, val depth: Int, val text: List<Span>) : Block
    data class Table(val rows: List<List<List<Span>>>) : Block
    data class Code(val text: String) : Block
    data class Picture(val alt: String, val name: String) : Block
    data class Video(val alt: String, val name: String) : Block
    data class Options(val options: List<Option>) : Block

    /** Pictures and videos right after each other; [first]: where they start in [swiped]. Only [grouped] makes it. */
    data class Media(val items: List<Shown>, val first: Int) : Block
}

/** One picture or video that can be shown big. */
data class Shown(val name: String, val caption: String, val video: Boolean = false)

/** One design to choose from: its name, its picture and a line about it. */
data class Option(val name: String, val picture: String, val line: List<Span>)

private const val PICK = "Pick one"

data class Span(val text: String, val bold: Boolean = false, val code: Boolean = false)

private val HEADING = Regex("""^(#{1,6})\s+(.*)""")
private val ITEM = Regex("""^(\s*)([-*+]|\d{1,3}[.)])\s+(.*)""")
private val RULE = Regex("""^\|?[\s:|-]*-[\s:|-]*$""")

// A code span first, so that a picture written inside one stays text.
private val MEDIA = Regex("""`[^`]*`|!\[([^\]]*)]\(([^)]*)\)""")
private val INLINE = Regex("""`([^`]+)`|\*\*(.+?)\*\*""")
private val PICTURES = setOf("png", "jpg", "jpeg", "webp", "gif")
private val VIDEOS = setOf("mp4", "webm")

fun parseReport(text: String): List<Block> {
    val lines = text.lines()
    val blocks = mutableListOf<Block>()
    // The paragraph or list item that the next line can go on with.
    val open = StringBuilder()
    var item: MatchResult? = null

    fun close() {
        val mark = item
        if (mark != null) {
            val (indent, marker) = mark.destructured
            flow(open.toString()) {
                Block.Item(if (marker[0].isDigit()) marker else "•", indent.length / 2, it)
            }.let(blocks::addAll)
        } else if (open.isNotEmpty()) {
            blocks.addAll(flow(open.toString(), Block::Para))
        }
        open.clear()
        item = null
    }

    var i = 0
    while (i < lines.size) {
        val line = lines[i]
        val trimmed = line.trim()
        val heading = HEADING.find(trimmed)
        val mark = ITEM.find(line)
        when {
            trimmed.startsWith("```") -> {
                close()
                val code = lines.drop(i + 1).takeWhile { !it.trim().startsWith("```") }
                blocks.add(Block.Code(code.joinToString("\n")))
                i += code.size + 1
            }
            trimmed.isEmpty() -> close()
            heading != null -> {
                close()
                blocks.add(Block.Heading(heading.groupValues[1].length, spans(heading.groupValues[2])))
            }
            trimmed.startsWith("|") && lines.getOrNull(i + 1)?.trim()?.matches(RULE) == true -> {
                close()
                val rows = mutableListOf(cells(trimmed))
                i += 2
                while (i < lines.size && lines[i].trim().startsWith("|")) rows.add(cells(lines[i++].trim()))
                val columns = rows[0].size
                blocks.add(Block.Table(rows.map { row -> List(columns) { spans(row.getOrElse(it) { "" }) } }))
                continue
            }
            mark != null -> {
                close()
                item = mark
                open.append(mark.groupValues[3])
            }
            else -> {
                if (open.isNotEmpty()) open.append(' ')
                open.append(trimmed)
            }
        }
        i++
    }
    close()
    return options(blocks)
}

/** The report as its page draws it, with every group of pictures and videos as one [Block.Media]. */
fun grouped(blocks: List<Block>): List<Block> {
    val out = mutableListOf<Block>()
    var count = 0
    for (block in blocks) {
        val shown = when (block) {
            is Block.Picture -> Shown(block.name, block.alt)
            is Block.Video -> Shown(block.name, block.alt, video = true)
            else -> null
        }
        if (shown == null) {
            out.add(block)
            continue
        }
        val last = out.lastOrNull() as? Block.Media
        if (last == null) out.add(Block.Media(listOf(shown), count)) else out[out.lastIndex] = last.copy(items = last.items + shown)
        count++
    }
    return out
}

/** What a swipe goes through, in the order of the report. The designs of `Pick one` are not in it. */
fun swiped(grouped: List<Block>): List<Shown> = grouped.filterIsInstance<Block.Media>().flatMap { it.items }

/** Cuts the `## Pick one` part into one block. A part with any other shape stays as it is written. */
private fun options(blocks: List<Block>): List<Block> {
    val start = blocks.indexOfFirst {
        it is Block.Heading && it.level == 2 && it.text.joinToString("") { span -> span.text }.equals(PICK, true)
    }
    if (start < 0) return blocks
    var end = start + 1
    while (end < blocks.size && !(blocks[end] as? Block.Heading).let { it != null && it.level <= 2 }) end++
    val part = blocks.subList(start + 1, end)
    val found = mutableListOf<Option>()
    var i = 0
    while (i < part.size) {
        val head = part[i] as? Block.Heading ?: return blocks
        val picture = part.getOrNull(i + 1) as? Block.Picture ?: return blocks
        val line = part.getOrNull(i + 2) as? Block.Para
        found.add(Option(head.text.joinToString("") { it.text }, picture.name, line?.text.orEmpty()))
        i += if (line == null) 2 else 3
    }
    if (found.size !in 2..4 || found.distinctBy { it.name }.size != found.size) return blocks
    return blocks.take(start) + Block.Options(found) + blocks.drop(end)
}

/** A run of text with its pictures and videos cut out, each on its own. */
private fun flow(text: String, words: (List<Span>) -> Block): List<Block> {
    val out = mutableListOf<Block>()
    var from = 0
    fun until(end: Int) {
        val part = text.substring(from, end).trim()
        if (part.isNotEmpty()) out.add(words(spans(part)))
    }
    for (found in MEDIA.findAll(text)) {
        if (found.value.startsWith("`")) continue
        val (alt, target) = found.destructured
        val name = fileName(target) ?: continue // stays in the text
        val type = name.substringAfterLast('.', "").lowercase()
        val media = when (type) {
            in PICTURES -> Block.Picture(alt, name)
            in VIDEOS -> Block.Video(alt, name)
            else -> continue
        }
        until(found.range.first)
        out.add(media)
        from = found.range.last + 1
    }
    until(text.length)
    return out
}

/** The bare file name a report points to, or null for a path or a web address. */
private fun fileName(target: String): String? {
    val name = try {
        URLDecoder.decode(target.trim().replace("+", "%2B"), "UTF-8")
    } catch (_: IllegalArgumentException) {
        target.trim() // a % that is just a %
    }
    return name.takeIf { '/' !in it && '\\' !in it }
}

/** The file [name] of the report's folder, or null when it is a link that leads out of it. */
fun inFolder(folder: File, name: String): File? {
    val file = File(folder, name)
    return file.takeIf { it.canonicalFile.parentFile == folder.canonicalFile }
}

/** Where a step's report is, or null when an id is not a plain folder name. */
fun reportFolder(vault: File, project: String, step: String): File? {
    if (listOf(project, step).any { it in setOf("", ".", "..") || '/' in it }) return null
    return File(vault, "projects/$project/reports/$step")
}

private fun cells(line: String): List<String> {
    val cells = mutableListOf<String>()
    val cell = StringBuilder()
    var code = false
    var i = 1 // after the first |
    while (i < line.length) {
        val c = line[i]
        if (c == '\\' && line.getOrNull(i + 1) == '|') {
            cell.append('|')
            i++
        } else if (c == '|' && !code) {
            cells.add(cell.toString().trim())
            cell.clear()
        } else {
            if (c == '`') code = !code
            cell.append(c)
        }
        i++
    }
    if (cell.isNotBlank()) cells.add(cell.toString().trim())
    return cells
}

fun spans(text: String): List<Span> {
    val out = mutableListOf<Span>()
    var from = 0
    for (found in INLINE.findAll(text)) {
        if (found.range.first > from) out.add(Span(text.substring(from, found.range.first)))
        val (code, bold) = found.destructured
        out.add(if (code.isNotEmpty()) Span(code, code = true) else Span(bold.replace("`", ""), bold = true))
        from = found.range.last + 1
    }
    if (from < text.length) out.add(Span(text.substring(from)))
    return out
}
