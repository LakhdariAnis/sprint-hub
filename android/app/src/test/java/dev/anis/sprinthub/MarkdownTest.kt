package dev.anis.sprinthub

import java.io.File
import java.nio.file.Files
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Test

class MarkdownTest {
    private fun text(block: Block) = when (block) {
        is Block.Para -> block.text.joinToString("") { it.text }
        else -> block.toString()
    }

    @Test
    fun a_report_as_runs_write_it() {
        val blocks = parseReport(
            """
            # 103 — Sign in

            You can sign in
            from the phone.

            ## What changed
            - The **first** line
              goes on here.
            - `uv run pytest` passed.
              - deeper

            1. one

            ## See it
            ![The page](1.png)
            ![Scroll, open](demo.mp4)

            | Check | Result |
            |---|:--:|
            | `a|b` | **ok** |
            | short |

            ```
            # not a heading
            ![no](x.png)
            ```
            """.trimIndent(),
        )
        assertEquals(
            listOf(
                Block.Heading(1, listOf(Span("103 — Sign in"))),
                Block.Para(listOf(Span("You can sign in from the phone."))),
                Block.Heading(2, listOf(Span("What changed"))),
                Block.Item("•", 0, listOf(Span("The "), Span("first", bold = true), Span(" line goes on here."))),
                Block.Item("•", 0, listOf(Span("uv run pytest", code = true), Span(" passed."))),
                Block.Item("•", 1, listOf(Span("deeper"))),
                Block.Item("1.", 0, listOf(Span("one"))),
                Block.Heading(2, listOf(Span("See it"))),
                Block.Picture("The page", "1.png"),
                Block.Video("Scroll, open", "demo.mp4"),
                Block.Table(
                    listOf(
                        listOf(listOf(Span("Check")), listOf(Span("Result"))),
                        listOf(listOf(Span("a|b", code = true)), listOf(Span("ok", bold = true))),
                        listOf(listOf(Span("short")), emptyList()),
                    ),
                ),
                Block.Code("# not a heading\n![no](x.png)"),
            ),
            blocks,
        )
    }

    @Test
    fun a_path_or_a_web_address_stays_text() {
        for (target in listOf("../secret.png", "..%2Fsecret.png", "/sdcard/1.png", "https://x.test/1.png", "a/1.png", "..", "notes.txt")) {
            val line = "see ![it]($target)"
            assertEquals(target, listOf(line), parseReport(line).map(::text))
        }
        assertEquals(listOf("`![it](1.png)`".trim('`')), parseReport("`![it](1.png)`").map(::text))
        assertEquals(listOf(Block.Picture("", "a b.png")), parseReport("![](a%20b.png)"))
    }

    @Test
    fun only_files_of_the_folder() {
        val root = Files.createTempDirectory("report").toFile()
        val folder = File(root, "103").apply { mkdir() }
        File(root, "secret.png").writeText("x")
        Files.createSymbolicLink(File(folder, "out.png").toPath(), File(root, "secret.png").toPath())
        assertNull(inFolder(folder, "out.png"))
        assertNotNull(inFolder(folder, "not-synced-yet.png"))
        root.deleteRecursively()

        assertEquals(File("/v/projects/demo/reports/103"), reportFolder(File("/v"), "demo", "103"))
        assertNull(reportFolder(File("/v"), "..", "103"))
        assertNull(reportFolder(File("/v"), "demo", "../../x"))
    }
}

class GroupsTest {
    private fun of(text: String) = grouped(parseReport(text))

    @Test
    fun pictures_right_after_each_other_are_one_group() {
        val got = of("![a](1.png)\n\n![](2.png)\n![v](demo.mp4)\n\ntext\n\n![b](3.png)")
        val groups = got.filterIsInstance<Block.Media>()
        assertEquals(listOf(0 to 3, 3 to 1), groups.map { it.first to it.items.size })
        assertEquals(3, got.size) // group, text, group
        assertEquals(listOf("1.png", "2.png", "demo.mp4", "3.png"), swiped(got).map { it.name })
        assertEquals(listOf(false, false, true, false), swiped(got).map { it.video })
        assertEquals(listOf("a", "", "v", "b"), swiped(got).map { it.caption })
    }

    @Test
    fun one_picture_and_none() {
        assertEquals(listOf(Shown("1.png", "a")), swiped(of("# t\n![a](1.png)")))
        assertEquals(emptyList<Shown>(), swiped(of("# t\n\nwords")))
        assertEquals(emptyList<Shown>(), swiped(of("")))
    }

    @Test
    fun the_designs_are_not_in_the_swipe_of_the_report() {
        val got = of("![a](1.png)\n\n## Pick one\n\n### A\n![](a.png)\n\n### B\n![](b.png)")
        assertEquals(listOf("1.png"), swiped(got).map { it.name })
        assertEquals(1, got.filterIsInstance<Block.Options>().size)
    }
}

class PicturesTest {
    @Test
    fun decoded_at_screen_size() {
        assertEquals(1080 to 607, fitted(1920, 1080, 1080, 4_000_000))
        assertEquals(400 to 300, fitted(400, 300, 1080, 4_000_000))
        val (w, h) = fitted(1000, 100_000, 1080, 4_000_000)
        assert(w * h <= 4_000_000 && w > 0)
        assertEquals(1 to 3_999_999, fitted(1, 3_999_999, 1080, 4_000_000))
    }
}

class DemoReportTest {
    @Test
    fun the_report_the_emulator_shows() {
        val folder = File(System.getProperty("fixtures"), "reports/demo/103")
        val blocks = parseReport(File(folder, "report.md").readText())
        assertEquals(listOf("1.png", "2.png", "3.png"), blocks.filterIsInstance<Block.Picture>().map { it.name })
        assertEquals(listOf("demo.mp4"), blocks.filterIsInstance<Block.Video>().map { it.name })
        assertEquals(1, blocks.filterIsInstance<Block.Table>().size)
    }
}
