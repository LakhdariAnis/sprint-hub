package dev.anis.sprinthub

import java.io.File
import java.time.OffsetDateTime
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

/** The same example files as hubd's tests. */
private val fixtures = File(System.getProperty("fixtures")!!)
private val example = File(fixtures, "state.json").readText()

private fun changed(change: JSONObject.() -> Unit) = JSONObject(example).apply(change).toString()

private fun troubleOf(text: String) = assertThrows(TroubleException::class.java) { parseState(text) }.trouble

class StateTest {
    @Test
    fun `the example file gives its projects`() {
        val state = parseState(example)
        assertEquals(OffsetDateTime.parse("2026-12-22T14:35:10+01:00"), state.writtenAt)
        assertEquals(listOf("demo", "Internship", "notes", "robot arm"), state.projects.map { it.name })
        assertEquals(listOf("de", "in", "no", "ra"), state.projects.map { it.short })
        assertEquals(listOf("needs you", "needs you", "running", "quiet"), state.projects.map { it.state })
        assertEquals(listOf(0.75f, null, 0.25f, 0.5f), state.projects.map { it.done })
        assertEquals(
            listOf("sprint 1, 3 h left", "3 mails to check", "sprint 3, 5 h left", "sprint 2, 8.5 h left"),
            state.projects.map(::leftText),
        )
    }

    @Test
    fun `what needs Anis is oldest first, whatever the order in the file`() {
        val reversed = changed {
            val needs = getJSONArray("needs")
            put("needs", org.json.JSONArray(List(needs.length()) { needs.get(needs.length() - 1 - it) }))
        }
        for (text in listOf(example, reversed)) {
            assertEquals(
                listOf("mail", "stopped", "check", "permission", "question", "question"),
                parseState(text).needs.map { it.kind },
            )
        }
    }

    @Test
    fun `offsets count when needs are ordered`() {
        val state = parseState(
            changed { getJSONArray("needs").getJSONObject(5).put("since", "2026-12-22T07:00:00Z") },
        )
        assertEquals("question", state.needs.first().kind) // 07:00Z is before 09:00+01:00
    }

    @Test
    fun `the same need twice is one card`() {
        val twice = changed { getJSONArray("needs").let { it.put(it.getJSONObject(0)) } }
        assertEquals(6, parseState(twice).needs.size)
    }

    @Test
    fun `a finished step brings its report`() {
        val check = parseState(example).needs.single { it.kind == "check" }
        assertEquals(2 to 1, check.report!!.pictures to check.report!!.videos)
    }

    @Test
    fun `every step with a run is one card, also two of one project`() {
        val running = parseState(example).running
        assertEquals(listOf("demo/104", "notes/301", "notes/302"), running.map { it.key })
        assertEquals(2 to 3, running[1].tasksDone to running[1].tasks)
    }

    @Test
    fun `a project has its sprints, the current one first, and the steps in their order`() {
        val notes = parseState(example).projects.single { it.id == "notes" }
        assertEquals(listOf(3, 4), notes.groups.map { it.sprint })
        assertEquals(listOf(false, true), notes.groups.map { it.parallel })
        assertEquals(listOf("300", "301", "302", "303"), notes.groups[0].steps.map { it.step })
        assertEquals(listOf("stopped", "question", "question"), notes.needs.map { it.kind })
        // An older sprint that waits for its approval stands under the current one.
        assertEquals(listOf(2, 1), parseState(example).projects.single { it.id == "robot-arm" }.groups.map { it.sprint })
    }

    @Test
    fun `a bulk run, what a step will do and the project of a deadline are read`() {
        val state = parseState(example)
        val notes = state.projects.single { it.id == "notes" }
        val run = notes.bulk.single()
        assertEquals(listOf("stopped", "401", "merge conflict in sync.py"), listOf(run.state, run.step, run.why))
        assertEquals("One note, or all of them, can be saved as a file.", notes.groups[0].steps.last().about?.goal)
        assertEquals(3, notes.groups[0].steps.last().about?.tasks?.size)
        assertEquals(listOf(null, "notes", "demo"), state.deadlines.map { it.project })
        val old = parseState(
            changed {
                remove("bulk")
                getJSONArray("steps").let { for (n in 0 until it.length()) it.getJSONObject(n).remove("about") }
            },
        )
        assertTrue(old.projects.all { it.bulk.isEmpty() })
    }

    @Test
    fun `an empty state is no trouble`() {
        assertTrue(parseState(File(fixtures, "state-empty.json").readText()).projects.isEmpty())
    }

    @Test
    fun `a file that is not a state is broken`() {
        val bad = listOf(
            "", "{", "[]", "null", example.take(example.length / 2),
            changed { remove("version") },
            changed { remove("projects") },
            changed { put("written_at", "yesterday") },
            changed { getJSONArray("projects").getJSONObject(0).remove("hours_left") },
            changed { getJSONArray("projects").put(0, "demo") },
            changed { remove("needs") },
            changed { getJSONArray("steps").getJSONObject(0).remove("run") },
            changed { getJSONArray("needs").getJSONObject(0).put("since", "today") },
        )
        for (text in bad) assertEquals(text.take(60), Trouble.BROKEN, troubleOf(text))
    }

    @Test
    fun `a newer version is said as such, whatever else is in it`() {
        assertEquals(Trouble.NEWER, troubleOf("""{"version": 2}"""))
        assertEquals(Trouble.NEWER, troubleOf(changed { put("version", 2) }))
    }

    @Test
    fun `the laptop is old after 10 minutes`() {
        val written = OffsetDateTime.parse("2026-12-22T14:35:10+01:00")
        fun after(seconds: Long) = seenText(written, written.plusSeconds(seconds))
        assertEquals("Laptop seen just now", after(-30))
        assertEquals("Laptop seen just now", after(59))
        assertEquals("Laptop seen 9 min ago", after(599))
        assertEquals("Laptop not seen for 10 min, this can be old", after(600))
        assertEquals("Laptop not seen for 23 h, this can be old", after(86_399))
        assertEquals("Laptop not seen for 1 day, this can be old", after(86_400))
        assertFalse(isOld(written, OffsetDateTime.parse("2026-12-22T13:36:00Z")))
    }
}

class WordsTest {
    private val state = parseState(example)
    private val now = OffsetDateTime.parse("2026-12-22T14:35:00+01:00")

    @Test
    fun `each need says who and what`() {
        val names = state.projects.associate { it.id to it.name }
        assertEquals(
            listOf(
                "Internship mails",
                "notes 401 stopped",
                "demo 103 is done",
                "demo 104 waits for a permission",
                "notes 302 asks",
                "notes 302 asks",
            ),
            state.needs.map { needTitle(it, names.getValue(it.project)) },
        )
        assertEquals("Report ready, 2 pictures, 1 video", needText(state.needs[2]))
        assertTrue(needText(state.needs[3]).endsWith("It waits at the laptop: answer it there."))
        assertFalse(needText(state.needs[5]).contains('`'))
        assertEquals("5 h ago", agoText(state.needs[0].since, now))
        assertEquals("just now", agoText(now.plusMinutes(3), now))
    }

    @Test
    fun `a running step says minutes and checklist`() {
        assertEquals("12 min, sprint 3, checklist 2 of 3", runningText(state.running[1], now))
        assertEquals("0 min, sprint 3, checklist 2 of 3", runningText(state.running[1], now.minusHours(2)))
    }

    @Test
    fun `a step in its project says where it stands`() {
        val notes = state.projects.single { it.id == "notes" }
        assertEquals(
            listOf("done", "running, checklist 2 of 3", "asks, checklist 1 of 2", "to do, needs 302",
                "changes asked", "to do, needs 401"),
            notes.groups.flatMap { it.steps }.map(::stepText),
        )
        assertEquals("Sprint 4, parallel", groupTitle(notes.groups[1]))
        assertEquals("0 of 2 steps done, 0 checked", groupText(notes.groups[1]))
    }
}

class VaultTest {
    @get:Rule
    val tmp = TemporaryFolder()

    private val hub by lazy { File(tmp.root, "Hub") }
    private val vault by lazy { Vault(hub, File(tmp.root, "copy.json")) }

    private fun write(text: String) {
        vault.phone.mkdirs()
        File(vault.phone, "state.json").writeText(text)
    }

    @Test
    fun `nothing there yet`() {
        assertNull(vault.last().state)
        assertEquals(Trouble.NO_FOLDER, vault.read().trouble)
        hub.mkdirs()
        assertEquals(Trouble.NO_FILE, vault.read().trouble)
        assertNull(vault.read().state)
    }

    @Test
    fun `the last good state stays when the file goes bad`() {
        write(example)
        assertNull(vault.read().trouble)
        assertEquals(4, vault.last().state!!.projects.size)

        for ((text, trouble) in listOf("{" to Trouble.BROKEN, """{"version": 2}""" to Trouble.NEWER)) {
            write(text)
            val seen = vault.read()
            assertEquals(trouble, seen.trouble)
            assertEquals(4, seen.state!!.projects.size)
        }
        hub.deleteRecursively()
        assertEquals(Trouble.NO_FOLDER, vault.read().trouble)
        assertEquals(4, vault.last().state!!.projects.size)
        vault.forget()
        assertNull(vault.last().state)
    }

    @Test
    fun `a picked folder becomes a path`() {
        val primary = File("/storage/emulated/0")
        assertEquals("/storage/emulated/0/Hub", pickedFolder("primary:Hub", primary)!!.path)
        assertEquals("/storage/emulated/0/a/b", pickedFolder("primary:a/b", primary)!!.path)
        assertEquals("/storage/emulated/0", pickedFolder("primary:", primary)!!.path)
        assertEquals("/storage/emulated/0/Documents/Hub", pickedFolder("home:Hub", primary)!!.path)
        assertEquals("/storage/1A2B-3C4D/Hub", pickedFolder("1A2B-3C4D:Hub", primary)!!.path)
        assertNull(pickedFolder("something", primary))
    }

    @Test
    fun `questions, deadlines and the plan are read`() {
        val state = parseState(example)
        assertEquals(listOf("Yes" to "No", "`drafts/`" to "`old/`"), state.questions.take(2).map { it.options[0] to it.options[1] })
        assertEquals("`drafts/`", state.questions[1].recommended)
        assertEquals(listOf("Compilation TP report", "Search the notes", "Release notes"), state.deadlines.map { it.text })
        assertEquals(listOf(true, false, true), state.deadlines.map { it.tick })
        assertEquals(listOf("2026-12-22", "2026-12-23"), state.plan.map { it.date.toString() })
        assertEquals(Lane("notes", "alone", "303", "Export"), state.plan[1].lanes[1])
        assertEquals(listOf("301", "302", "303"), state.plan[1].goals["notes"])
    }

    @Test
    fun `late deadlines come first, whatever the order in the file`() {
        val reversed = changed {
            val list = getJSONArray("deadlines")
            put("deadlines", org.json.JSONArray(List(list.length()) { list.get(list.length() - 1 - it) }))
        }
        assertEquals(listOf("2026-12-20", "2026-12-23", "2026-12-25"), parseState(reversed).deadlines.map { it.date.toString() })
    }

    @Test
    fun `a question card has its answers, a refused answer is never lost`() {
        val needs = parseState(example).needs.filter { it.kind == "question" }
        assertEquals(listOf(null, "`drafts/`"), needs.map { it.question?.recommended })
        assertTrue(sideBySide(needs[0].question!!.options, 411f, 1f))
        fun answer(question: String) = Tap(
            "1", "answer", "notes", "302", null, OffsetDateTime.parse("2026-12-22T14:40:00+01:00"),
            result = "refused", reason = "no", question = question,
        )
        assertTrue(lostAnswers(listOf(answer(needs[0].text)), needs).isEmpty()) // said on its card
        assertEquals(1, lostAnswers(listOf(answer("gone?")), needs).size)
    }
}
