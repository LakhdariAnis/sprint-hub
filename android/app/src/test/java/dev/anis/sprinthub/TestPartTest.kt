package dev.anis.sprinthub

import java.io.File
import java.time.OffsetDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

private val fixtures = File(System.getProperty("fixtures")!!)
private val state = parseState(File(fixtures, "state.json").readText())
private const val KEY = "DEM0DEM0DEM0DEM0DEM0"
private val now = OffsetDateTime.parse("2026-12-22T14:40:00+01:00")

class TestPartTest {
    private val screen = state.screen!!

    @Test
    fun `the screen and what to try are read`() {
        assertEquals("demo" to "103", screen.project to screen.step)
        val steps = state.projects.flatMap { it.groups }.flatMap { it.steps }
        assertEquals(mapOf("demo/103" to true, "robot-arm/21" to false), steps.filter { it.test != null }.associate { it.key to it.test!!.opens })
    }

    @Test
    fun `the password hubd wrote opens into the link`() {
        assertEquals(
            true,
            vncLink(KEY, screen.secret, now)!!.matches(
                Regex("""vnc://[0-9.]+:\d+\?VncUsername=[^&]+&VncPassword=0f1e2d3c4b5a69788796a5b4c3d2e1f0&ConnectionName=laptop"""),
            ),
        )
    }

    @Test
    fun `a password that cannot be read gives no link`() {
        assertNull(vncLink("DEM0DEM0DEM0DEM0DEM1", screen.secret, now))
        val changed = screen.secret.toCharArray().also { it[30] = if (it[30] == 'A') 'B' else 'A' }
        assertNull(vncLink(KEY, String(changed), now))
        assertNull(vncLink(KEY, "not base64!", now))
        assertNull(vncLink(KEY, "AAAA", now))
    }

    @Test
    fun `the time running out gives no link`() {
        assertNull(vncLink(KEY, screen.secret, now.plusHours(1)))
    }
}
