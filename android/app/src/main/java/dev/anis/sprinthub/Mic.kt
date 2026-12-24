package dev.anis.sprinthub

import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import androidx.activity.ComponentActivity
import androidx.activity.compose.LocalActivity
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver

/** Where Settings keeps the language to speak in. */
fun speechPrefs(context: Context) = context.getSharedPreferences("speech", Context.MODE_PRIVATE)

/**
 * The microphone of one message field, on Android's recognizer: on the phone itself where it can. The app has no
 * internet permission; what the recognizer does is Android's.
 */
class Mic(private val context: Context) {
    var listening by mutableStateOf(false)
        private set

    /** The one line about why there are no words. */
    var problem by mutableStateOf<String?>(null)
    var levels by mutableStateOf(emptyList<Float>())
        private set
    private var recognizer: SpeechRecognizer? = null
    private var stopping = false

    /** [onWords] gets all that was said so far, again with each word. */
    fun start(onWords: (String) -> Unit) {
        cancel()
        problem = null
        val onPhone = Build.VERSION.SDK_INT >= 31 && SpeechRecognizer.isOnDeviceRecognitionAvailable(context)
        if (!onPhone && !SpeechRecognizer.isRecognitionAvailable(context)) {
            problem = NO_SPEECH
            return
        }
        val language = speechPrefs(context).getString("language", "").orEmpty()
        val new = if (onPhone) {
            SpeechRecognizer.createOnDeviceSpeechRecognizer(context)
        } else {
            SpeechRecognizer.createSpeechRecognizer(context)
        }
        recognizer = new
        new.setRecognitionListener(object : RecognitionListener {
            // An answer of a session that was cancelled must not write into the field.
            private val mine get() = recognizer === new

            private fun words(results: Bundle?) {
                results?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull()?.let(onWords)
            }

            override fun onPartialResults(partialResults: Bundle?) {
                if (mine) words(partialResults)
            }

            override fun onResults(results: Bundle?) {
                if (!mine) return
                words(results)
                cancel()
            }

            override fun onError(error: Int) {
                if (!mine) return
                // He stopped it: that nothing more was heard is no news.
                if (!stopping) problem = speechProblem(error, language)
                cancel()
            }

            override fun onRmsChanged(rmsdB: Float) {
                // Android's levels run from about -2 (quiet) to 10.
                if (mine) levels = (levels + (rmsdB + 2) / 12).takeLast(4)
            }

            override fun onReadyForSpeech(params: Bundle?) {}
            override fun onBeginningOfSpeech() {}
            override fun onBufferReceived(buffer: ByteArray?) {}
            override fun onEndOfSpeech() {}
            override fun onEvent(eventType: Int, params: Bundle?) {}
        })
        val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
            .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            .putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
            .putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE, true)
        if (language.isNotEmpty()) intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE, language)
        new.startListening(intent)
        listening = true
    }

    /** A tap on the microphone: the recognizer still gives its last words. A second tap does not wait for them. */
    fun finish() {
        if (stopping) return cancel()
        stopping = true
        recognizer?.stopListening()
    }

    /** At once. The words that are in the field stay. */
    fun cancel() {
        recognizer?.destroy()
        recognizer = null
        stopping = false
        listening = false
        levels = emptyList()
    }
}

/** It stops listening when the page or the app goes away. */
@Composable
fun rememberMic(): Mic {
    val context = LocalContext.current
    val mic = remember { Mic(context) }
    val activity = LocalActivity.current as? ComponentActivity
    DisposableEffect(mic, activity) {
        val observer = LifecycleEventObserver { _, event -> if (event == Lifecycle.Event.ON_STOP) mic.cancel() }
        activity?.lifecycle?.addObserver(observer)
        onDispose {
            activity?.lifecycle?.removeObserver(observer)
            mic.cancel()
        }
    }
    return mic
}
