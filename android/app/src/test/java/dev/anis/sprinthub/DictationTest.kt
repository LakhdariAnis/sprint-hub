package dev.anis.sprinthub

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class DictationTest {
    @Test
    fun intoAnEmptyField() {
        assertEquals("run the tests" to 13, Dictation("", 0).with(" run the tests "))
    }

    @Test
    fun intoAHalfWrittenField() {
        assertEquals("please run it" to 10, Dictation("please it", 6).with("run"))
        assertEquals("please run" to 10, Dictation("please", 6).with("run"))
        assertEquals("run it, now" to 6, Dictation(", now", 0).with("run it"))
        assertEquals("go now" to 2, Dictation("now", 0).with("go"))
    }

    @Test
    fun aSelectionIsReplaced() {
        assertEquals("run these now" to 9, Dictation("run this now", 4, 8).with("these"))
    }

    @Test
    fun aStopInTheMiddleKeepsWhatWasHeard() {
        val dictation = Dictation("say: ", 5)
        assertEquals("say: write" to 10, dictation.with("write"))
        // Each partial result replaces the one before, it does not add to it.
        assertEquals("say: write the steps" to 20, dictation.with("write the steps"))
        // Stopped before a word: the field stays as it was.
        assertEquals("say: " to 5, dictation.with(""))
    }

    @Test
    fun eachErrorSaysWhatToDo() {
        for (code in 1..14) assertTrue(speechProblem(code, "").endsWith("."))
        assertEquals("Nothing heard. Tap the microphone and speak.", speechProblem(7, ""))
        assertEquals(NO_MICROPHONE, speechProblem(9, ""))
        assertTrue(speechProblem(13, "fr-FR").startsWith("French is not installed."))
        assertTrue(speechProblem(12, "").startsWith("The phone's language is not installed."))
        assertTrue("internet" in speechProblem(2, "de-DE"))
    }

    @Test
    fun timeAndWave() {
        assertEquals("0:07", spokenTime(7))
        assertEquals("1:05", spokenTime(65))
        assertEquals("▁▁▁▇", wave(listOf(1f)))
        assertEquals("▁▄▇▇", wave(listOf(0.5f, -1f, 0.5f, 1f, 5f)))
    }
}
