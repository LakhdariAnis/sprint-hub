package dev.anis.sprinthub

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class SwipeTest {
    @Test
    fun `only a long sideways finger swipes`() {
        assertEquals(1, swipeWay(100f, 10f, 72f))
        assertEquals(-1, swipeWay(-100f, -10f, 72f))
        assertEquals(0, swipeWay(40f, 0f, 72f)) // half
        assertEquals(0, swipeWay(100f, 80f, 72f)) // slanted
        assertEquals(0, swipeWay(0f, 300f, 72f)) // scroll
    }

    @Test
    fun `the edges are Android's`() {
        assertTrue(fromEdge(10f, 1000f, 32f, 32f))
        assertTrue(fromEdge(990f, 1000f, 32f, 32f))
        assertFalse(fromEdge(500f, 1000f, 32f, 32f))
    }

    @Test
    fun `a chat and a report say what is wrong with the file`() {
        assertTrue("Update this app" in troubleLine(Trouble.NEWER)!!)
        assertTrue("cannot be read" in troubleLine(Trouble.BROKEN)!!)
        assertNull(troubleLine(Trouble.NO_FILE))
        assertNull(troubleLine(null))
    }

    @Test
    fun `left goes to the next tab, right to the one before, and it stops at the ends`() {
        val tabs = Tabs(listOf("a", "b"), "a")
        assertEquals("b", beside(tabs, -1))
        assertNull(beside(tabs, 1))
        assertEquals("a", beside(Tabs(listOf("a", "b"), "b"), 1))
        assertNull(beside(Tabs(emptyList(), null), -1))
    }
}
