package dev.anis.sprinthub

import android.Manifest
import android.annotation.SuppressLint
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.os.FileObserver
import android.os.Handler
import android.os.Looper
import android.provider.DocumentsContract
import android.provider.Settings
import android.view.accessibility.AccessibilityManager
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.toArgb
import androidx.core.content.edit
import androidx.core.graphics.drawable.toDrawable
import java.io.File
import java.io.IOException
import java.time.OffsetDateTime
import java.util.concurrent.Executors

class MainActivity : ComponentActivity() {
    private val prefs by lazy { getSharedPreferences("app", MODE_PRIVATE) }
    private val main = Handler(Looper.getMainLooper())
    private var observer: FileObserver? = null // only the disk thread touches it

    @Volatile private var started = false
    @Volatile private lateinit var vault: Vault
    private var theme: String? = null
    private var follow by mutableStateOf(true)
    private var folder by mutableStateOf("")
    private var tabs by mutableStateOf(Tabs(emptyList(), null))
    private var seen by mutableStateOf(Seen(null, null))
    private var allowed by mutableStateOf(false)
    private var now by mutableStateOf(OffsetDateTime.now())
    private var pickProblem by mutableStateOf(false)
    private val secret by lazy { Secret(File(filesDir, "phone.key")) }
    private val outbox by lazy { Outbox(File(filesDir, "outbox")) }
    private var key by mutableStateOf<String?>(null)
    private var taps by mutableStateOf(emptyList<Tap>())
    private var sendProblem by mutableStateOf<String?>(null)
    private var ticked by mutableStateOf(emptySet<String>())
    private val checks = mutableMapOf<String, Tap>()
    private val held = Held({ run, millis -> main.postDelayed(run, millis) }, main::removeCallbacks) { ticked = it }

    private val clock = object : Runnable {
        override fun run() {
            now = OffsetDateTime.now()
            main.postDelayed(this, 30_000)
        }
    }

    private val again = Runnable { watch() }

    private val picker = registerForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri ->
        if (uri != null) picked(uri)
    }
    private val oldPermission = registerForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        // Refused for good: Android does not ask again, only its settings can change it.
        if (!ok && !shouldShowRequestPermissionRationale(Manifest.permission.WRITE_EXTERNAL_STORAGE)) {
            startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, myself()))
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        open(File(prefs.getString("folder", null) ?: defaultFolder()))
        seen = vault.last()
        theme = seen.state?.theme ?: prefs.getString("theme", null)
        follow = prefs.getBoolean("follow", true)
        wear()
        prefs.getString("tabs", null)?.let { tabs = Tabs.of(it) } ?: openFirst()
        allowed = mayRead()
        key = secret.load()
        taps = outbox.all()
        setContent {
            App(
                allowed = allowed,
                seen = seen,
                now = now,
                folder = folder,
                pickProblem = pickProblem,
                onAllow = ::askAccess,
                onPick = { picker.launch(null) },
                phone = Phone(
                    link(key, seen),
                    // A check in its Undo time counts already.
                    taps + checks.filterKeys { it in ticked }.values,
                    sendProblem,
                    { action, fields -> send(action, fields) },
                    ::dismiss,
                    draft = { prefs.getString("draft:$it", null).orEmpty() },
                    saveDraft = { step, text -> prefs.edit { putString("draft:$step", text) } },
                    say = ::say,
                    held = ticked,
                    tick = ::tick,
                    undo = held::undo,
                    takeOut = ::takeOut,
                    check = ::check,
                ),
                tabs = tabs,
                onTabs = ::keep,
                onPair = ::pair,
                follow = follow,
                onFollow = {
                    follow = it
                    prefs.edit { putBoolean("follow", it) }
                    wear()
                },
            )
        }
    }

    override fun onStart() {
        super.onStart()
        started = true
        clock.run()
        allowed = mayRead()
        watch()
    }

    override fun onStop() {
        held.flush()
        started = false
        main.removeCallbacks(clock)
        disk.execute {
            observer?.stopWatching()
            observer = null
        }
        super.onStop()
    }

    /** Puts on the colours of [theme], also around the page. */
    private fun wear() {
        Ink.palette = paletteFor(follow, theme)
        val clear = Color.TRANSPARENT
        val bars = if (Ink.palette.light) SystemBarStyle.light(clear, clear) else SystemBarStyle.dark(clear)
        enableEdgeToEdge(bars, bars)
        window.setBackgroundDrawable(Ink.bg.toArgb().toDrawable())
    }

    private fun keep(new: Tabs) {
        tabs = new
        prefs.edit { putString("tabs", new.text) }
    }

    /** Anis has not opened or closed a project yet. */
    private fun openFirst() {
        seen.state?.let { Tabs.first(it.projects) }?.let(::keep)
    }

    private fun open(folder: File) {
        vault = Vault(folder, File(filesDir, "state.json"))
        this.folder = folder.path
    }

    /** Reads the file now, and again each time Syncthing puts a new one there. */
    private fun watch(): Unit = disk.execute {
        observer?.stopWatching()
        observer = null
        if (!started || !mayRead()) return@execute
        val phone = vault.phone
        // Before the first sync there is no phone/ yet: wait for it in the nearest folder that is there.
        val there = generateSequence(phone) { it.parentFile }.first { it.isDirectory }
        observer = object : FileObserver(there, CREATE or CLOSE_WRITE or MOVED_TO or DELETE or DELETE_SELF or MOVE_SELF) {
            override fun onEvent(event: Int, path: String?) {
                if (!isChange(event)) return
                if (there == phone && path != null && path != "state.json") return
                // The event comes about 2 ms before the renamed file can be read: at once would give the old one.
                main.removeCallbacks(again)
                main.postDelayed(again, 200)
            }
        }.apply { startWatching() }
        read()
    }

    private fun read() {
        val from = vault
        val new = from.read()
        val sent = outbox.update(from.folder, new.state?.acks.orEmpty(), OffsetDateTime.now())
        main.post {
            if (from !== vault) return@post // another folder was picked meanwhile
            seen = new
            if (!prefs.contains("tabs")) openFirst()
            // None in the file: the last ones stay.
            new.state?.theme?.takeIf { it != theme }?.let {
                theme = it
                wear()
                prefs.edit { putString("theme", it) }
            }
            // The laptop has the changes now: their text is not needed any more.
            val waited = taps.filter { it.waiting }.map { it.id }.toSet()
            prefs.edit {
                for (tap in sent.filter { it.id in waited && it.result == "done" }) {
                    if (tap.action == "changes") remove("draft:${tap.project}/${tap.step}")
                    if (tap.action == "answer") remove("draft:${answerDraft(tap.project, tap.step, tap.question)}")
                }
            }
            taps = sent
            now = OffsetDateTime.now()
        }
    }

    private fun picked(uri: Uri) {
        val document = DocumentsContract.getTreeDocumentId(uri)
        @Suppress("DEPRECATION") // the app works with paths, as Syncthing does
        val path = if (uri.authority == PHONE_STORAGE) {
            pickedFolder(document, Environment.getExternalStorageDirectory())
        } else {
            null
        }
        pickProblem = path == null
        if (path == null || path == vault.folder) return
        prefs.edit { putString("folder", path.path) }
        held.clear()
        val old = vault
        open(path)
        seen = Seen(null, null)
        // Another vault has other projects.
        tabs = Tabs(emptyList(), null)
        prefs.edit { remove("tabs") }
        taps = emptyList()
        disk.execute {
            old.forget()
            outbox.forget()
        }
        watch()
    }

    /** The text of a message is kept until it is in the vault. */
    private fun say(project: String, step: String, text: String, sent: (Boolean) -> Unit) =
        send("message", linkedMapOf("project" to project, "step" to step, "text" to text.trim())) { written ->
            val draft = "draft:msg:$project/$step"
            if (written && prefs.getString(draft, null) == text) prefs.edit { remove(draft) }
            sent(written)
        }

    private fun send(action: String, fields: Map<String, Any?>, after: (written: Boolean) -> Unit = {}) {
        val code = key ?: return
        val to = vault.folder
        sendProblem = null
        // On the disk thread one after the other: the second of two quick taps finds the first one waiting.
        disk.execute {
            val problem = try {
                outbox.send(to, code, action, fields, OffsetDateTime.now())
                null
            } catch (_: IOException) {
                "Not sent: the app cannot write in $to."
            }
            val sent = outbox.all()
            main.post {
                taps = sent
                sendProblem = problem
                after(problem == null)
            }
        }
    }

    /** Sent only after a few seconds, longer for someone who needs longer to reach Undo. */
    private fun tick(deadline: Deadline) =
        held.hold(deadlineKey(deadline), undoMillis()) { send("deadline", deadlineFields(deadline)) }

    private fun takeOut(date: String, project: String) = held.hold(takeOutKey(date, project), undoMillis()) {
        // The laptop wants a mode here too; it means nothing.
        send("plan", planFields(date, project, "alone", null))
    }

    private fun check(action: String, fields: Map<String, Any?>) {
        val tap = heldCheck(action, fields, OffsetDateTime.now())
        checks[tap.id] = tap
        held.hold(tap.id, undoMillis()) { send(action, fields) }
    }

    private fun undoMillis(): Long = getSystemService(AccessibilityManager::class.java)
        .getRecommendedTimeoutMillis(UNDO_MILLIS, AccessibilityManager.FLAG_CONTENT_CONTROLS).toLong()

    private fun dismiss(id: String) = disk.execute {
        outbox.drop(id)
        val sent = outbox.all()
        main.post { taps = sent }
    }

    /** Why the code is not taken, or null: the phone is paired. */
    private fun pair(typed: String): String? {
        codeProblem(typed, seen.state?.keyCheck)?.let { return it }
        val new = keyFromCode(typed)!!
        val other = new != key
        if (!secret.save(new)) return "The code could not be kept on this phone."
        key = new
        // What was signed with another key never gets an answer.
        if (other) {
            taps = emptyList()
            disk.execute { outbox.forget() }
        }
        return null
    }

    private fun mayRead(): Boolean = if (Build.VERSION.SDK_INT >= 30) {
        Environment.isExternalStorageManager()
    } else {
        checkSelfPermission(Manifest.permission.WRITE_EXTERNAL_STORAGE) == PackageManager.PERMISSION_GRANTED
    }

    private fun askAccess() {
        if (Build.VERSION.SDK_INT < 30) return oldPermission.launch(Manifest.permission.WRITE_EXTERNAL_STORAGE)
        try {
            startActivity(Intent(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION, myself()))
        } catch (_: ActivityNotFoundException) {
            startActivity(Intent(Settings.ACTION_MANAGE_ALL_FILES_ACCESS_PERMISSION))
        }
    }

    private fun myself() = Uri.fromParts("package", packageName, null)

    @SuppressLint("SdCardPath")
    private fun defaultFolder() = "/storage/emulated/0/Hub"
}

/** One thread for the whole app, so reads never overtake each other. */
private val disk = Executors.newSingleThreadExecutor()
private const val UNDO_MILLIS = 5_000
private const val PHONE_STORAGE = "com.android.externalstorage.documents"
