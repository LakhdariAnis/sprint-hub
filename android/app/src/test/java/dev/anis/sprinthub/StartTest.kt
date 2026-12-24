package dev.anis.sprinthub

import java.io.File
import java.time.OffsetDateTime
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

private val example = File(System.getProperty("fixtures")!!, "state.json").readText()
private val now = OffsetDateTime.parse("2026-12-22T14:36:00+01:00")

private fun project(id: String, change: JSONObject.() -> Unit = {}) =
    parseState(JSONObject(example).apply(change).toString()).projects.single { it.id == id }

private fun Project.sprint(n: Int) = groups.single { it.sprint == n }
private fun Project.step(id: String) = groups.flatMap { it.steps }.single { it.step == id }

private fun JSONObject.step(key: String): JSONObject = getJSONArray("steps").let { all ->
    List(all.length()) { all.getJSONObject(it) }.single { "${it.get("project")}/${it.get("step")}" == key }
}

private fun JSONObject.sprint(project: String, n: Int): JSONObject = getJSONArray("sprints").let { all ->
    List(all.length()) { all.getJSONObject(it) }.single { it.get("project") == project && it.getInt("sprint") == n }
}

private fun tap(action: String, step: String?, sprint: Int? = null, steps: List<String> = emptyList(), at: OffsetDateTime = now) =
    Tap("1", action, "notes", step, sprint, at, steps = steps)

private fun buttons(p: Project, sprint: Int, vararg taps: Tap) =
    acts(p, p.sprint(sprint), taps.toList(), Link.READY, now).map { "${it.mark} ${it.text}" }

class StartTest {
    @Test
    fun `under a running bulk run one button stops it`() {
        assertEquals(listOf("[=] stop 301, then 303"), buttons(project("notes"), 3))
        assertTrue(buttons(project("notes"), 3, tap("stop_bulk", null, 3)).isEmpty())
    }

    @Test
    fun `a stopped run offers the steps again, each after the one it needs`() {
        assertEquals(listOf("> run 401 402"), buttons(project("notes"), 4))
        assertNull(noBulkText(project("notes"), project("notes").sprint(4)))
    }

    @Test
    fun `a running step has a stop button and nothing to start`() {
        val p = project("notes") { put("bulk", JSONArray()) }
        assertEquals(listOf("[=] stop 301"), buttons(p, 3))
        assertTrue(buttons(p, 3, tap("stop_step", "301")).isEmpty())
    }

    @Test
    fun `a stopped step goes on, and a run starts with it`() {
        val p = project("notes") {
            put("bulk", JSONArray())
            step("notes/301").put("run", "gone")
            step("notes/302").put("state", "done").put("run", JSONObject.NULL)
            step("notes/303").put("blocked", JSONObject.NULL)
            sprint("notes", 3).put("busy", "301").put("bulk_no", JSONObject.NULL)
        }
        assertEquals(listOf("> go on 301", "> run 301 303"), buttons(p, 3))
        assertEquals(Mark.GONE, markOf(p.step("301")))
        assertEquals("301 has the folder", whyNotStart(p.sprint(3), p.step("303")))
        assertEquals("301 has the folder", whyNotBulk(p.sprint(3), p.step("303"), emptyList()))
        assertNull(whyNotBulk(p.sprint(3), p.step("303"), listOf("301")))
    }

    @Test
    fun `a step a bulk run cannot take says why`() {
        val p = project("notes") { sprint("notes", 4).put("with_me", JSONObject().put("401", "Anis picks")) }
        val group = p.sprint(4)
        assertEquals("with you: Anis picks", whyNotBulk(group, p.step("401"), emptyList()))
        assertNull(whyNotStart(group, p.step("401"))) // alone it can
        assertEquals("needs 401", whyNotBulk(group, p.step("402"), emptyList()))
        assertTrue(buttons(p, 4).isEmpty())
        val off = project("notes") { sprint("notes", 4).put("bulk_no", "bulk needs review: sprint") }
        assertEquals("No bulk run: bulk needs review: sprint", noBulkText(off, off.sprint(4)))
        assertTrue(buttons(off, 4).isEmpty())
    }

    @Test
    fun `a start on its way hides the buttons until it is too old to count`() {
        val p = project("notes")
        val sent = tap("start_bulk", null, 4, listOf("401", "402"))
        assertTrue(buttons(p, 4, sent).isEmpty())
        assertEquals(NOT_SEEN, rowNow(p, p.sprint(4), p.step("402"), listOf(sent), now).under)
        assertEquals(Mark.SENT, rowNow(p, p.sprint(4), p.step("402"), listOf(sent), now).mark)
        val old = tap("start_bulk", null, 4, listOf("401", "402"), now.minusHours(1))
        assertEquals(listOf("> run 401 402"), buttons(p, 4, old))
        assertEquals(TOO_LATE, rowNow(p, p.sprint(4), p.step("402"), listOf(old), now).under)
        assertFalse(canStart(p, p.sprint(4), p.step("401"), listOf(sent), Link.READY, now))
        assertTrue(canStart(p, p.sprint(4), p.step("401"), emptyList(), Link.READY, now))
    }

    @Test
    fun `rows of a run say in line`() {
        val p = project("notes")
        val row = rowNow(p, p.sprint(3), p.step("303"), emptyList(), now)
        assertEquals(Mark.IN_LINE to "in line", row.mark to row.under)
    }

    @Test
    fun `no button for a phone that only reads, or an older laptop`() {
        val p = project("notes")
        assertTrue(acts(p, p.sprint(4), emptyList(), Link.UNPAIRED, now).isEmpty())
        val older = project("notes") {
            val rows = getJSONArray("sprints")
            for (n in 0 until rows.length()) listOf("busy", "bulk_no", "needs", "with_me", "models").forEach(rows.getJSONObject(n)::remove)
        }
        assertTrue(buttons(older, 4).isEmpty())
    }

    @Test
    fun `a long run fits on its button, and the models are read`() {
        assertEquals("run 1 2 3 and 2 more", Act.Run(1, listOf("1", "2", "3", "4", "5")).text)
        assertEquals("opus", project("notes").sprint(4).models["401"])
    }
}
