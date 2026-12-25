package dev.anis.sprinthub

import java.io.File
import java.time.OffsetDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Rule
import org.junit.rules.TemporaryFolder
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

    @get:Rule val temp = TemporaryFolder()

    private val step = state.projects.flatMap { it.groups }.flatMap { it.steps }.first { it.key == "demo/103" }
    private val off = now.plusHours(1)

    private fun tap(action: String, id: String = "1", at: OffsetDateTime = now, result: String? = null) =
        Tap(id, action, "demo", "103", null, at, result, "Tailscale does not run on the laptop".takeIf { result == "refused" }, at.takeIf { result != null })

    private fun of(
        screen: Shared? = null,
        taps: List<Tap> = emptyList(),
        link: String? = "vnc://x",
        tailnet: Boolean = true,
        seen: OffsetDateTime = now,
        at: OffsetDateTime = now,
        of: Step = step,
    ) = trying(of, screen, taps, Link.READY, link, tailnet, seen, at)

    @Test
    fun `each state of the panel`() {
        assertEquals(Trying.Offer(null), of())
        assertEquals(Trying.Waiting, of(taps = listOf(tap("screen_on"))))
        assertEquals(Trying.Ready("vnc://x"), of(screen, listOf(tap("screen_on", result = "done"))))
        assertEquals(Trying.Unreadable, of(screen, link = null))
        assertEquals(Trying.Closing, of(screen, listOf(tap("screen_off"))))
        assertEquals(Trying.Offer(null), of(taps = listOf(tap("screen_on"), tap("screen_off", "2"))))
        assertEquals(
            Trying.Offer("Tailscale does not run on the laptop"),
            of(taps = listOf(tap("screen_on", result = "refused"))),
        )
        val other = Shared("demo", "104", screen.until, screen.secret)
        assertEquals(Trying.Other("104"), of(other))
    }

    @Test
    fun `the laptop off and no Tailscale are told apart`() {
        assertEquals(Trying.LaptopOff, of(seen = now.minusHours(3)))
        assertEquals(Trying.NoTailscale, of(tailnet = false))
        assertEquals(Trying.NoTailscale, of(screen, tailnet = false))
        assertEquals(Trying.LaptopOff, of(seen = now.minusHours(3), tailnet = false))
    }

    @Test
    fun `the time running out`() {
        assertEquals("the laptop shows its screen, 24 min left", screenLine(screen, emptyList(), now))
        assertEquals("the laptop shows its screen, 1 min left", screenLine(screen, emptyList(), screen.until.minusSeconds(1)))
        assertNull(screenLine(screen, emptyList(), screen.until))
        assertEquals(Trying.Offer(null), of(screen, at = off, seen = off))
        // A tap the laptop never answered does not count after 5 minutes.
        assertEquals(Trying.Offer(null), of(taps = listOf(tap("screen_on", at = now.minusMinutes(5)))))
    }

    @Test
    fun `no panel without something to try`() {
        assertNull(of(of = state.projects.flatMap { it.groups }.flatMap { it.steps }.first { it.test == null }))
        assertNull(trying(step, null, emptyList(), Link.UNPAIRED, null, true, now, now))
    }

    @Test
    fun `checked and changes end the test of their step only`() {
        val fields = stepFields(step)
        assertEquals(true, endsTest("checked", fields, screen, emptyList(), now))
        assertEquals(true, endsTest("changes", fields, null, listOf(tap("screen_on")), now))
        assertEquals(true, endsTest("checked_steps", checkedFields("demo", listOf(step)), screen, emptyList(), now))
        assertEquals(false, endsTest("checked", fields + ("step" to "104"), screen, emptyList(), now))
        assertEquals(false, endsTest("checked", fields, null, emptyList(), now))
        assertEquals(false, endsTest("message", fields, screen, emptyList(), now))
    }

    @Test
    fun `a second tap on test is not sent, after stop it is`() {
        val outbox = Outbox(temp.newFolder("own"))
        val vault = temp.newFolder("Hub")
        fun send(action: String, fields: Map<String, Any?> = screenOnFields(step)) = outbox.send(vault, KEY, action, fields, now)
        val first = send("screen_on")!!
        assertEquals("screen", first.target)
        assertNull(send("screen_on"))
        send("screen_off", emptyMap())!!
        send("screen_on")!!
    }

    @Test
    fun `apps and a screen for no step are read, an old file has no apps`() {
        assertEquals("apart", screen.show)
        assertEquals(true, state.apps!!.isNotEmpty())
        val old = org.json.JSONObject(File(fixtures, "state.json").readText())
        old.remove("apps")
        old.getJSONObject("screen").put("project", org.json.JSONObject.NULL).put("step", org.json.JSONObject.NULL)
        val read = parseState(old.toString())
        assertNull(read.apps)
        assertNull(read.screen!!.step)
        assertEquals(Trying.Other(null), of(read.screen))
    }

    @Test
    fun `another app is a new tap, the same one again is not`() {
        val outbox = Outbox(temp.newFolder("own"))
        val vault = temp.newFolder("Hub")
        fun send(fields: Map<String, Any?>) = outbox.send(vault, KEY, "screen_on", fields, now)
        assertEquals("files", send(mapOf("app" to "files"))!!.app)
        assertNull(send(mapOf("app" to "files")))
        send(mapOf("app" to "browser"))!!
        assertEquals("whole", send(mapOf("show" to "whole"))!!.show)
        assertNull(send(mapOf("show" to "whole")))
        send(mapOf("app" to "files"))!!
    }

    @Test
    fun `only Tailscale's addresses count`() {
        fun ip(vararg parts: Int) = ByteArray(parts.size) { parts[it].toByte() }
        assertEquals(true, isTailscale(ip(100, 64, 0, 1)))
        assertEquals(true, isTailscale(ip(100, 127, 255, 254)))
        assertEquals(false, isTailscale(ip(100, 128, 0, 1)))
        assertEquals(false, isTailscale(ip(10, 0, 2, 16)))
        assertEquals(true, isTailscale(ip(0xfd, 0x7a, 0x11, 0x5c, 0xa1, 0xe0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1)))
        assertEquals(false, isTailscale(ByteArray(16)))
    }
}
