package dev.anis.sprinthub

import java.io.File
import java.time.OffsetDateTime
import java.time.ZoneId
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

private val fixtures = File(System.getProperty("fixtures")!!)
private val example = File(fixtures, "state.json").readText()
private val live = File(fixtures, "resources.json").readText()
private val zone = ZoneId.of("+01:00")

private fun at(time: String) = OffsetDateTime.parse("2026-12-22T$time+01:00")

class UsageTest {
    @Test
    fun `two accounts, each with what is known`() {
        val (claude, personal) = parseState(example).usage
        assertEquals("claude", claude.name)
        assertEquals(62, claude.fiveHour!!.percent)
        assertEquals("warn", claude.week!!.level)
        assertNull(personal.fiveHour)
        assertEquals(96, personal.week!!.percent)
        assertEquals("works", worksText(claude))
        assertEquals("Claude could not get it", worksText(personal))
    }

    @Test
    fun `each project says its account`() {
        val projects = parseState(example).projects
        assertEquals("personal", projects.single { it.id == "notes" }.account)
        assertEquals("claude", projects.single { it.id == "demo" }.account)
    }

    @Test
    fun `a state without the fields has no numbers, and no error`() {
        val old = JSONObject(example).apply {
            remove("usage")
            remove("resources")
            val projects = getJSONArray("projects")
            for (n in 0 until projects.length()) projects.getJSONObject(n).remove("account")
        }
        val state = parseState(old.toString())
        assertEquals(emptyList<Account>(), state.usage)
        assertNull(state.resources)
        assertNull(state.projects.first().account)
    }

    @Test
    fun `broken numbers do not hide the rest`() {
        val broken = JSONObject(example).put("usage", "x").put("resources", JSONObject())
        val state = parseState(broken.toString())
        assertEquals(emptyList<Account>(), state.usage)
        assertNull(state.resources)
        assertEquals(4, state.projects.size)
    }

    @Test
    fun `the PC and who takes it`() {
        val now = parseResources(live)!!
        assertEquals(61, now.pc.heat)
        assertEquals(19.0, now.pc.disk!!, 0.0)
        assertEquals(listOf("notes", "demo", "internship"), now.projects.map { it.project })
        val notes = now.projects.first()
        assertEquals(listOf("python", "claude", "node"), notes.items.first().programs.map { it.name })
        assertNull(notes.items.last().ram)
        assertEquals("? GB  ? %", takesText(null, null))
        assertEquals("3.1 GB  28 %", takesText(notes.ram, notes.cpu))
    }

    @Test
    fun `the newer numbers are shown`() {
        val old = parseState(example).resources!!
        val new = parseResources(live)!!
        assertTrue(new.at.isAfter(old.at))
        assertEquals(new.at, newer(old, new)!!.at)
        assertEquals(new.at, newer(new, old)!!.at)
        assertEquals(old.at, newer(old, null)!!.at)
        assertNull(newer(null, null))
        assertNull(parseResources("{"))
        assertNull(parseResources("""{"version": 2, "resources": {}}"""))
    }

    @Test
    fun `old numbers are old`() {
        assertFalse(accountOld(at("14:32:08"), at("14:42:00")))
        assertTrue(accountOld(at("14:32:08"), at("14:42:08")))
        assertTrue(accountOld(null, at("14:00:00")))
        assertFalse(pcOld(at("14:00:00"), at("14:00:59")))
        assertTrue(pcOld(at("14:00:00"), at("14:01:00")))
        assertEquals("12 s ago", agoText(at("14:00:00"), at("14:00:12")))
        assertEquals("0 s ago", agoText(at("14:00:05"), at("14:00:00")))
        assertEquals("3 h ago", agoText(at("11:00:00"), at("14:30:00")))
        assertEquals("never read", agoText(null, at("14:00:00")))
    }

    @Test
    fun `a limit that started again is not known`() {
        val (claude) = parseState(example).usage
        assertEquals(62, percentOf(claude.fiveHour, at("14:35:00")))
        assertNull(percentOf(claude.fiveHour, at("17:40:00")))
        assertNull(percentOf(null, at("14:00:00")))
        assertEquals("new at 17:40", resetText(claude.fiveHour, at("14:35:00"), zone))
        assertEquals("new Fri 16:00", resetText(claude.week, at("14:35:00"), zone))
        assertNull(resetText(claude.fiveHour, at("18:00:00"), zone))
    }

    @Test
    fun `the bulk sheet says what is left of the account, and how old that is`() {
        val (claude, personal) = parseState(example).usage
        assertEquals("claude account: 5 h 62 %, week 84 % used, 2 min ago", accountLine("claude", claude, at("14:35:00")))
        assertEquals(
            "personal account: 5 h not known, week 96 % used, 2 h ago",
            accountLine("personal", personal, at("14:35:00")),
        )
        assertEquals("backup account: 5 h not known, week not known used, never read", accountLine("backup", null, at("14:35:00")))
        assertEquals("warn", worst(claude, at("14:35:00")))
        assertEquals("full", worst(personal, at("14:35:00")))
        assertNull(worst(null, at("14:35:00")))
    }

    @Test
    fun `the small line scales and keeps gaps`() {
        assertEquals("▁ █", spark(listOf(0.0, null, 100.0), 0.0, 100.0))
        assertEquals("", spark(emptyList(), 0.0, 100.0))
    }
}
