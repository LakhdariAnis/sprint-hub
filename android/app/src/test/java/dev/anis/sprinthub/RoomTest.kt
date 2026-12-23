package dev.anis.sprinthub

import java.io.File
import java.time.OffsetDateTime
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

private val example = File(System.getProperty("fixtures")!!, "state.json").readText()

class RoomTest {
    @Test
    fun `a waiting run has its step, reason and since`() {
        val wait = parseState(example).projects.single { it.id == "notes" }.bulk.firstNotNullOf { it.wait }
        assertEquals("303", wait.step)
        assertEquals("waiting for RAM: needs 3 GB, 0.6 GB free for it", wait.reason)
        assertEquals(OffsetDateTime.parse("2026-12-22T14:05:00+01:00"), wait.since)
    }

    @Test
    fun `each reason has its short line`() {
        fun line(reason: String) = waitLine(Wait("1313", reason, OffsetDateTime.parse("2026-12-22T14:00:00Z")))
        assertEquals("1313 waits for RAM", line("waiting for RAM: needs 3 GB, the runs may take 1 GB more"))
        assertEquals("1313 waits for Away", line("waiting for Away: needs 6 GB, on Laptop the runs may take 4.5 GB"))
        assertEquals("1313 waits for disk space", line("waiting for disk space: 4 GB free, 10 GB needed (Settings)"))
        assertEquals("1313 waits for the emulator", line("waiting for the emulator, 1301 has it"))
        assertEquals("1313 waits for step 12", line("waiting for step 12: it runs in the same folder"))
        assertEquals("1313 waits for demo 1302", line("waiting for demo 1302: it is next, after 30 minutes without RAM"))
        assertEquals("1313 waits", line("1301 was started by hand and is not done yet"))
    }

    @Test
    fun `an old state has no profile and no wait, and no error`() {
        val old = JSONObject(example).apply {
            remove("profile")
            val runs = getJSONArray("bulk")
            for (n in 0 until runs.length()) runs.getJSONObject(n).remove("waiting")
        }
        val state = parseState(old.toString())
        assertNull(state.profile)
        assertNull(state.projects.flatMap { it.bulk }.firstNotNullOfOrNull { it.wait })
    }

    @Test
    fun `a tap on its way is what he chose, a refused one is not`() {
        val profile = parseState(example).profile!!
        assertEquals("auto", chosen(profile, emptyList()))
        val tap = Tap("1", "profile", "", null, null, OffsetDateTime.parse("2026-12-22T14:00:00Z"), text = "away")
        assertEquals("away", chosen(profile, listOf(tap)))
        assertEquals("auto", chosen(profile, listOf(tap.copy(result = "refused"))))
    }
}
