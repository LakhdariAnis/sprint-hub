package dev.anis.sprinthub

import java.io.File
import java.time.OffsetDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

private val state = parseState(File(System.getProperty("fixtures")!!, "state.json").readText())
private val now = OffsetDateTime.parse("2026-12-22T14:40:00+01:00")

class LaptopTest {
    private val screen = state.screen!!
    private val apps = listOf(PcApp("b", "Blender"), PcApp("c", "Calculator"), PcApp("d", "Document Viewer"), PcApp("z", "Zed"))

    private fun tap(action: String, id: String = "1", at: OffsetDateTime = now, result: String? = null) = Tap(
        id, action, "", null, null, at, result, "Blender is open on the laptop".takeIf { result == "refused" },
        at.takeIf { result != null }, app = "b".takeIf { action == "screen_on" },
    )

    private fun of(
        screen: Shared? = null,
        taps: List<Tap> = emptyList(),
        link: String? = "vnc://x",
        tailnet: Boolean = true,
        seen: OffsetDateTime = now,
        at: OffsetDateTime = now,
    ) = laptopState(screen, taps, Link.READY, link, tailnet, seen, at)

    @Test
    fun `each state of the page`() {
        assertEquals(LaptopState.Idle(null), of())
        assertEquals(LaptopState.Waiting, of(taps = listOf(tap("screen_on"))))
        assertEquals(LaptopState.On("vnc://x", false, 24, null), of(screen, listOf(tap("screen_on", result = "done"))))
        assertEquals(LaptopState.On(null, false, 24, null), of(screen, link = null))
        assertEquals(LaptopState.On("vnc://x", false, 24, "Blender is open on the laptop"), of(screen, listOf(tap("screen_on", result = "refused"))))
        assertEquals(LaptopState.Idle("Blender is open on the laptop"), of(taps = listOf(tap("screen_on", result = "refused"))))
        // A second app, or the whole screen, while one is on.
        assertEquals(LaptopState.Waiting, of(screen, listOf(tap("screen_on"))))
        assertEquals(LaptopState.Closing, of(screen, listOf(tap("screen_off"))))
        assertEquals(LaptopState.Idle(null), of(taps = listOf(tap("screen_on"), tap("screen_off", "2"))))
        assertEquals(LaptopState.Off, of(seen = now.minusHours(3)))
        assertEquals(LaptopState.NoTailscale, of(screen, tailnet = false))
        assertNull(laptopState(screen, emptyList(), Link.UNPAIRED, null, true, now, now))
    }

    @Test
    fun `the tile says how long it still lasts`() {
        assertEquals("files, browser, its screen", laptopLine(null, now))
        assertEquals("shows its screen, 24 min left", laptopLine(screen, now))
        assertEquals("files, browser, its screen", laptopLine(screen, screen.until))
    }

    @Test
    fun `search, and the ones used last on top`() {
        assertEquals(listOf("b", "c", "d", "z"), appList(apps, emptyList(), "").map { it.id })
        assertEquals(listOf("z", "c", "b", "d"), appList(apps, listOf("z", "files", "c"), "").map { it.id })
        assertEquals(listOf("d"), appList(apps, listOf("z"), " view").map { it.id })
        assertEquals(emptyList<PcApp>(), appList(apps, listOf("z"), "gimp"))
        assertEquals(listOf("c", "z"), used(listOf("z", "c"), "c"))
        assertEquals(20, used((1..20).map { "$it" }, "new").size)
    }

    @Test
    fun `the screen opens by itself once the laptop says done, and not long after`() {
        val done = tap("screen_on", result = "done")
        assertNull(opensNow(null, "vnc://x", now))
        assertNull(opensNow(tap("screen_on"), "vnc://x", now))
        assertNull(opensNow(done, null, now))
        assertEquals(true, opensNow(done, "vnc://x", now))
        assertEquals(false, opensNow(done, "vnc://x", now.plusMinutes(1)))
        assertEquals(false, opensNow(tap("screen_on", result = "refused"), "vnc://x", now))
    }
}
