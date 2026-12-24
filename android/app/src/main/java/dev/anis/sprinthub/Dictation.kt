package dev.anis.sprinthub

/** What the field held when the microphone was tapped: spoken words replace [start]..[end]. */
class Dictation(private val text: String, start: Int, end: Int = start) {
    private val from = minOf(start, end).coerceIn(0, text.length)
    private val to = maxOf(start, end).coerceIn(0, text.length)

    /** The field with [words] in it, and where the cursor stands then. Nothing heard changes nothing. */
    fun with(words: String): Pair<String, Int> {
        val said = words.trim()
        if (said.isEmpty()) return text to to
        val before = text.substring(0, from)
        val after = text.substring(to)
        val lead = if (before.isEmpty() || before.last().isWhitespace()) "" else " "
        val tail = if (after.isEmpty() || after.first().isWhitespace() || after.first() in ".,;:!?)") "" else " "
        val head = before + lead + said
        return head + tail + after to head.length
    }
}

/** The languages to speak in; the empty one is the phone's. */
val SPEECH_LANGUAGES = listOf(
    "" to "The phone's",
    "en-US" to "English",
    "fr-FR" to "French",
    "de-DE" to "German",
    "ar-DZ" to "Arabic",
)

const val NO_SPEECH = "This phone has no speech recognition. Turn on or install Speech Services by Google."
const val NO_MICROPHONE = "No microphone. Tap here and allow it under Permissions."

/** One line for an error of Android's recognizer: what to do. [code] is a SpeechRecognizer.ERROR_ number. */
fun speechProblem(code: Int, language: String): String {
    val name = SPEECH_LANGUAGES.firstOrNull { it.first == language && language.isNotEmpty() }?.second ?: "The phone's language"
    return when (code) {
        1, 2, 4 -> "$name needs the internet. Download it for offline use in the phone's speech settings."
        3 -> "The microphone did not record. Close other apps that use it, then try again."
        6, 7 -> "Nothing heard. Tap the microphone and speak."
        8, 10, 11 -> "The speech recognition is busy. Try again in a moment."
        9 -> NO_MICROPHONE
        12, 13 -> "$name is not installed. Add it in the phone's speech settings, or pick another in Settings."
        else -> "The speech recognition stopped. Tap the microphone to try again."
    }
}

/** `0:07`. */
fun spokenTime(seconds: Int): String = "${seconds / 60}:${(seconds % 60).toString().padStart(2, '0')}"

/** Four bars for the last levels, each 0 (quiet) to 1 (loud). */
fun wave(levels: List<Float>): String =
    levels.takeLast(4).joinToString("") { "▁▂▃▄▅▆▇"[(it.coerceIn(0f, 1f) * 6).toInt()].toString() }.padStart(4, '▁')
