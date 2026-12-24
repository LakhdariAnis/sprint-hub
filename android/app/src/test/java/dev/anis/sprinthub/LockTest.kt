package dev.anis.sprinthub

import android.hardware.biometrics.BiometricPrompt
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class LockTest {
    private var now = 1_000_000L
    private val later = mutableListOf<Runnable>()
    private val lock = Lock({ now }, { run, _ -> later.add(run) }, { later.remove(it) })

    private fun away(minutes: Int) {
        lock.leave()
        now += minutes * 60_000L
        lock.come()
    }

    @Test
    fun `a new or killed app is locked and has no key`() {
        assertEquals(Locked.ASK, lock.why)
        assertNull(lock.key)
        lock.come()
        assertEquals(Locked.ASK, lock.why)
    }

    @Test
    fun `one minute away changes nothing`() {
        lock.open("key")
        away(1)
        assertNull(lock.why)
        assertEquals("key", lock.key)
        assertEquals("a lock from before must not come later", 0, later.size)
    }

    @Test
    fun `three minutes away lock it, also when the phone slept`() {
        lock.open("key")
        away(3) // the timer never ran
        assertEquals(Locked.ASK, lock.why)
        assertNull(lock.key)
    }

    @Test
    fun `nothing is drawn when Android draws before it says that he is back`() {
        lock.open("key")
        lock.leave()
        now += 60_000
        assertFalse(lock.hides)
        now += 60_000
        assertTrue(lock.hides)
        lock.come()
        lock.open("key")
        now += 600_000
        assertFalse("he only reads", lock.hides)
    }

    @Test
    fun `the key is dropped while he is still away`() {
        lock.open("key")
        lock.leave()
        later.single().run()
        assertEquals(Locked.ASK, lock.why)
        assertNull(lock.key)
    }

    @Test
    fun `each time he comes back it asks again, whatever stood there`() {
        for (why in Locked.entries) {
            lock.close(why)
            away(0)
            assertEquals(Locked.ASK, lock.why)
        }
    }

    @Test
    fun `a phone that is not paired opens too`() {
        lock.open(null)
        assertNull(lock.why)
        lock.pairedWith("key")
        assertEquals("key", lock.key)
    }

    @Test
    fun `a new code on a locked phone does not open it`() {
        lock.close(Locked.GONE)
        lock.pairedWith("key")
        assertEquals(Locked.GONE, lock.why)
        assertNull(lock.key)
    }

    @Test
    fun `what Android says decides the page`() {
        assertEquals(Locked.OUT, lockedAfter(BiometricPrompt.BIOMETRIC_ERROR_LOCKOUT))
        assertEquals(Locked.OUT, lockedAfter(BiometricPrompt.BIOMETRIC_ERROR_LOCKOUT_PERMANENT))
        assertEquals(Locked.NONE, lockedAfter(BiometricPrompt.BIOMETRIC_ERROR_NO_BIOMETRICS))
        assertEquals(Locked.SHUT, lockedAfter(BiometricPrompt.BIOMETRIC_ERROR_USER_CANCELED))
        assertEquals(Locked.SHUT, lockedAfter(BiometricPrompt.BIOMETRIC_ERROR_CANCELED))
    }

    @Test
    fun `a new finger needs the code the laptop has now`() {
        val key = "DEM0DEM0DEM0DEM0DEM0"
        assertNull(codeProblem(key, keyCheck(key), locked = true))
        assertNotNull(codeProblem(key, "00000000", locked = true))
        // Else any 20 letters would open an app whose laptop said nothing yet.
        assertNotNull(codeProblem(key, null, locked = true))
        assertNull(codeProblem(key, null))
    }
}
