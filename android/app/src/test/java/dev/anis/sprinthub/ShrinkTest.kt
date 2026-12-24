package dev.anis.sprinthub

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Test

class ShrinkTest {
    @Test
    fun `the long side is at most 2000, and nothing grows`() {
        assertEquals(2000 to 1500, small(4000, 3000))
        assertEquals(1500 to 2000, small(3000, 4000))
        assertEquals(900 to 2000, small(1080, 2400))
        assertEquals(800 to 600, small(800, 600))
        assertEquals(2000 to 1, small(10_000, 1))
    }

    private fun part(kind: Int, body: String) =
        byteArrayOf(-1, kind.toByte(), 0, (body.length + 2).toByte()) + body.toByteArray()

    private val start = byteArrayOf(-1, 0xd8.toByte())
    private val pixels = byteArrayOf(-1, 0xda.toByte(), 0, 2, 7, 7, -1, 0xd9.toByte())

    @Test
    fun `a jpeg keeps its pixels and colours, not the place`() {
        val jfif = part(0xe0, "JFIF")
        val profile = part(0xe2, "ICC_PROFILE colours")
        val table = part(0xdb, "table")
        val extra = part(0xe1, "Exif GPS 35.19 N") + part(0xe1, "http://ns.adobe.com/xap") + part(0xfe, "comment") +
            part(0xe2, "MPF")
        assertArrayEquals(start + jfif + profile + table + pixels, bare(start + jfif + extra + profile + table + pixels))
    }

    @Test
    fun `half a file does not break it`() {
        assertArrayEquals(start, bare(start))
        bare(start + byteArrayOf(-1, 0xe2.toByte(), 9, 9))
        bare(byteArrayOf(1))
    }
}
