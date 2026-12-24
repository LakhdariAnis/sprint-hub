package dev.anis.sprinthub

import org.junit.Assert.assertTrue
import org.junit.Test

class MotionTest {
    @Test
    fun `every move takes 120 to 250 ms`() {
        for (time in listOf(Motion.PRESS, Motion.MESSAGE, Motion.PAGE, Motion.CHANGE)) assertTrue("$time", time in 120..250)
    }
}
