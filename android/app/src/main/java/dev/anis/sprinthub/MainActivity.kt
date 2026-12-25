package dev.anis.sprinthub

import android.Manifest
import android.annotation.SuppressLint
import android.app.NotificationManager
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.content.SharedPreferences
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.hardware.biometrics.BiometricManager
import android.hardware.biometrics.BiometricPrompt
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.CancellationSignal
import android.os.Environment
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.provider.DocumentsContract
import android.provider.Settings
import android.view.WindowManager
import android.view.accessibility.AccessibilityManager
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.LocalIndication
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.toArgb
import androidx.core.content.FileProvider
import androidx.core.content.IntentCompat
import androidx.core.content.edit
import androidx.core.graphics.drawable.toDrawable
import java.io.File
import java.io.IOException
import java.time.OffsetDateTime
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

class MainActivity : ComponentActivity() {
    private val prefs by lazy { getSharedPreferences("app", MODE_PRIVATE) }
    private val main = Handler(Looper.getMainLooper())
    private var observer: Watching? = null // only the disk thread touches it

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
    private val secret by lazy { Secret(filesDir) }
    private val outbox by lazy { Outbox(File(filesDir, "outbox")) }
    /** Android's sheet, while it asks for the finger. */
    private var asking: CancellationSignal? = null
    /** The page of an open app stood on the window last. */
    private var opened = false
    private var taps by mutableStateOf(emptyList<Tap>())
    private var tailnet by mutableStateOf(true)
    private var sendProblem by mutableStateOf<String?>(null)
    private var bells by mutableStateOf(Bells())
    private var mayRing by mutableStateOf(true)
    private var refused by mutableStateOf(false)
    /** Where a notification leads, until it is open. */
    private var toOpen by mutableStateOf<String?>(null)
    private val bellPrefs by lazy { getSharedPreferences(BELLS, MODE_PRIVATE) }
    // Also a mute on the notification itself, while the app is open.
    private val bellsChanged = SharedPreferences.OnSharedPreferenceChangeListener { from, key ->
        if (key != TOLD) bells = Bells.of(from)
    }
    private var ticked by mutableStateOf(emptySet<String>())
    private val checks = mutableMapOf<String, Tap>()
    private val held = Held({ run, millis -> main.postDelayed(run, millis) }, main::removeCallbacks) { ticked = it }

    private val clock = object : Runnable {
        override fun run() {
            now = OffsetDateTime.now()
            tailnet = onTailnet()
            main.postDelayed(this, 30_000)
        }
    }

    private val again = Runnable { watch() }

    private val picker = registerForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri ->
        if (uri != null) picked(uri)
    }
    private val attached by lazy { attached(filesDir) }

    private val gallery = registerForActivityResult(ActivityResultContracts.PickMultipleVisualMedia(MOST_PICTURES)) {
        val field = prefs.getString(TAKING, null)
        if (field != null && it.isNotEmpty()) attached.take(field, it, applicationContext.contentResolver)
    }
    private val camera = registerForActivityResult(ActivityResultContracts.TakePicture()) { taken ->
        val field = prefs.getString(TAKING, null)
        val photo = photo()
        if (field != null && taken) {
            // The camera's own file says where it was taken: gone as soon as the small one is there.
            attached.take(field, listOf(Uri.fromFile(photo)), applicationContext.contentResolver) { photo.delete() }
        } else {
            photo.delete()
        }
    }

    private val oldPermission = registerForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        // Refused for good: Android does not ask again, only its settings can change it.
        if (!ok && !shouldShowRequestPermissionRationale(Manifest.permission.WRITE_EXTERNAL_STORAGE)) {
            startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, myself()))
        }
    }

    private val ringPermission = registerForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        mayRing = ok
        refused = !ok
        if (ok) ring(bells.copy(on = true))
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // Opened anew, not turned: the process can still be the one of before.
        if (savedInstanceState == null) lock.close(Locked.ASK)
        if (savedInstanceState == null && intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY == 0) takeShared(intent)
        // Android keeps a picture of each app for its list of last apps, taken while this one is still open.
        if (Build.VERSION.SDK_INT >= 33) setRecentsScreenshotEnabled(false)
        open(vaultFolder(this))
        bells = Bells.of(bellPrefs)
        bellPrefs.registerOnSharedPreferenceChangeListener(bellsChanged)
        // Not again when Android makes the page anew, or when it comes from the list of last apps.
        if (savedInstanceState != null) {
            toOpen = savedInstanceState.getString(BellService.PLACE)
        } else if (intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY == 0) {
            toOpen = intent.getStringExtra(BellService.PLACE)
        }
        seen = vault.last()
        theme = seen.state?.theme ?: prefs.getString("theme", null)
        follow = prefs.getBoolean("follow", true)
        wear()
        prefs.getString("tabs", null)?.let { tabs = Tabs.of(it) } ?: openFirst()
        allowed = mayRead()
        taps = outbox.all()
        setContent {
            val why = lock.why
            SideEffect { opened = why == null }
            // Where he was stays, for after the finger.
            val kept = rememberSaveableStateHolder()
            if (why != null) {
                CompositionLocalProvider(LocalIndication provides GiveWay) { LockPage(why, ::ask, ::fingerSettings, ::pair) }
                return@setContent
            }
            // On, but Android was told no since: it shows as off.
            val shown = BellSwitch(bells.copy(on = bells.on && mayRing), refused && !mayRing, ::ring)
            val pics = Pics(
                of = { attached.drafts[it].orEmpty() },
                busy = { (attached.busy[it] ?: 0) > 0 },
                problem = { attached.problems[it] },
                gallery = ::fromGallery,
                camera = ::fromCamera,
                drop = attached::drop,
                full = { attached.say(it, FULL) },
                move = attached::move,
                clear = attached::clear,
                sent = { attached.sent[it].orEmpty() },
            )
            val locals = arrayOf(LocalBells provides shown, LocalPics provides pics, LocalIndication provides GiveWay)
            kept.SaveableStateProvider("app") { CompositionLocalProvider(*locals) { App(
                open = toOpen,
                onOpened = { toOpen = null },
                allowed = allowed,
                seen = seen,
                now = now,
                folder = folder,
                pickProblem = pickProblem,
                onAllow = ::askAccess,
                onPick = { picker.launch(null) },
                phone = Phone(
                    link(lock.key, seen),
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
                    post = ::send,
                    look = ::sayLooking,
                    tailnet = tailnet,
                    vnc = lock.key?.let { key -> seen.state?.screen?.let { vncLink(key, it.secret, now) } },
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
            ) } }
        }
        // Back after a long time: what stood there before must not flash.
        window.decorView.viewTreeObserver.addOnPreDrawListener { !lock.hides || !opened }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        outState.putString(BellService.PLACE, toOpen)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        intent.getStringExtra(BellService.PLACE)?.let { toOpen = it }
        takeShared(intent)
        // In front already, with the sheet cancelled: Android does not resume it anew.
        if (started && lock.why != null) ask()
    }

    override fun onDestroy() {
        bellPrefs.unregisterOnSharedPreferenceChangeListener(bellsChanged)
        super.onDestroy()
    }

    /** Asks Android first when they are turned on. After two times no it does not ask any more: its setting is left. */
    private fun ring(new: Bells) {
        if (new.on && !mayRing) {
            when {
                refused || Build.VERSION.SDK_INT < 33 -> startActivity(
                    Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, packageName),
                )
                else -> ringPermission.launch(Manifest.permission.POST_NOTIFICATIONS)
            }
            return
        }
        new.save(bellPrefs)
        bells = new
        BellService.look(this)
    }

    override fun onStart() {
        super.onStart()
        lock.come()
        started = true
        clock.run()
        allowed = mayRead()
        mayRing = getSystemService(NotificationManager::class.java).areNotificationsEnabled()
        if (bells.on) BellService.look(this)
        watch()
    }

    override fun onResume() {
        super.onResume()
        if (Build.VERSION.SDK_INT < 33) window.clearFlags(WindowManager.LayoutParams.FLAG_SECURE)
        tailnet = onTailnet() // back from the Tailscale app
        if (lock.why != null) ask()
    }

    override fun onPause() {
        // The way to stay out of the list of last apps before Android 13, and he can still take screenshots.
        if (Build.VERSION.SDK_INT < 33) window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        super.onPause()
    }

    /** Android's own sheet: a strong finger or face, never the PIN. */
    private fun ask() {
        if (asking != null) return
        val biometrics = getSystemService(BiometricManager::class.java)
        val can = if (Build.VERSION.SDK_INT >= 30) {
            biometrics.canAuthenticate(BiometricManager.Authenticators.BIOMETRIC_STRONG)
        } else {
            @Suppress("DEPRECATION")
            biometrics.canAuthenticate()
        }
        if (can == BiometricManager.BIOMETRIC_ERROR_NONE_ENROLLED || can == BiometricManager.BIOMETRIC_ERROR_NO_HARDWARE) {
            return lock.close(Locked.NONE)
        }
        val cipher = if (secret.there) secret.cipher() ?: return lock.close(Locked.GONE) else null
        lock.close(Locked.ASK)
        val signal = CancellationSignal()
        asking = signal
        val answer = object : BiometricPrompt.AuthenticationCallback() {
            override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) {
                if (asking !== signal) return
                asking = null
                if (cipher == null) return lock.open(secret.takeOver())
                val key = secret.open(cipher)
                if (key == null) lock.close(Locked.GONE) else lock.open(key)
            }

            override fun onAuthenticationError(errorCode: Int, errString: CharSequence?) {
                if (asking !== signal) return
                asking = null
                lock.close(lockedAfter(errorCode))
            }
        }
        val sheet = BiometricPrompt.Builder(this)
            .setTitle("Confirm that it is you") // Android 15 puts the name of the app over it
            .setNegativeButton("Cancel", mainExecutor) { _, _ ->
                answer.onAuthenticationError(BiometricPrompt.BIOMETRIC_ERROR_USER_CANCELED, null)
            }
            .apply {
                if (Build.VERSION.SDK_INT >= 30) setAllowedAuthenticators(BiometricManager.Authenticators.BIOMETRIC_STRONG)
            }
            .build()
        if (cipher == null) {
            sheet.authenticate(signal, mainExecutor, answer)
        } else {
            sheet.authenticate(BiometricPrompt.CryptoObject(cipher), signal, mainExecutor, answer)
        }
    }

    private fun fingerSettings() = try {
        @Suppress("DEPRECATION") // the newer one also offers a face
        startActivity(Intent(Settings.ACTION_FINGERPRINT_ENROLL))
    } catch (_: ActivityNotFoundException) {
        startActivity(Intent(Settings.ACTION_SECURITY_SETTINGS))
    }

    override fun onStop() {
        held.flush()
        lock.leave()
        asking.also { asking = null }?.cancel()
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
        observer = watchPhone(vault.phone, setOf("state.json", "resources.json", "files.json")) {
            // The event comes about 2 ms before the renamed file can be read: at once would give the old one.
            main.removeCallbacks(again)
            main.postDelayed(again, 200)
        }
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
            // Told by the laptop: a refused answer is a question again.
            if (bells.on && sent != taps) BellService.look(this)
            taps = sent
            now = OffsetDateTime.now()
            tailnet = onTailnet()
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
        bellPrefs.edit { remove(TOLD) }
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
        if (bells.on) BellService.look(this)
        watch()
    }

    /** Pictures from *Share* in another app. The finger comes first, then the question which chat. */
    private fun takeShared(intent: Intent) {
        val uris = when (intent.action) {
            Intent.ACTION_SEND -> listOfNotNull(IntentCompat.getParcelableExtra(intent, Intent.EXTRA_STREAM, Uri::class.java))
            Intent.ACTION_SEND_MULTIPLE ->
                IntentCompat.getParcelableArrayListExtra(intent, Intent.EXTRA_STREAM, Uri::class.java).orEmpty()
            else -> return
        }.filter { fromOutside(it.scheme, it.authority, "$packageName.camera") }
        if (uris.isEmpty()) return
        lock.close(Locked.ASK)
        // Now, while the other app's yes holds: before the finger they are only copied, nothing is shown.
        attached.clear(SHARED)
        attached.take(SHARED, uris, applicationContext.contentResolver)
    }

    private fun fromGallery(field: String) {
        // Kept: Android can end the app while the other one is in front.
        prefs.edit { putString(TAKING, field) }
        gallery.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
    }

    /** Android's camera app takes it, into a file of this app: no camera permission. */
    private fun fromCamera(field: String) {
        prefs.edit { putString(TAKING, field) }
        val photo = photo().apply { parentFile?.mkdirs() }
        try {
            camera.launch(FileProvider.getUriForFile(this, "$packageName.camera", photo))
        } catch (_: ActivityNotFoundException) {
            attached.say(field, "This phone has no camera app.")
        }
    }

    private fun photo() = File(cacheDir, "camera/photo.jpg")

    /** The text of a message is kept until it is in the vault. */
    private fun say(project: String, step: String, text: String, sent: (Boolean) -> Unit) =
        send("message", messageFields(project, step, text)) { written ->
            val draft = "draft:msg:$project/$step"
            if (written != null && prefs.getString(draft, null) == text) prefs.edit { remove(draft) }
            sent(written != null)
        }

    private fun send(
        action: String,
        fields: Map<String, Any?>,
        pictures: List<File> = emptyList(),
        after: (Tap?) -> Unit = {},
    ) {
        val code = lock.key ?: return
        val to = vault.folder
        endTest(action, fields)
        sendProblem = null
        // On the disk thread one after the other: the second of two quick taps finds the first one waiting.
        disk.execute {
            var tap: Tap? = null
            val problem = try {
                tap = outbox.send(to, code, action, fields, OffsetDateTime.now(), pictures)
                tap?.let { attached.wasSent(pictures, it.id) }
                null
            } catch (_: IOException) {
                "Not sent: the app cannot write in $to."
            }
            val sent = outbox.all()
            main.post {
                taps = sent
                sendProblem = problem
                if (bells.on) BellService.look(this)
                after(tap)
            }
        }
    }

    /** The usage page is open: the laptop sends new numbers for 2 minutes more. */
    private fun sayLooking() {
        val code = lock.key ?: return
        val to = vault.folder
        disk.execute { outbox.look(to, code, OffsetDateTime.now()) }
    }

    /** Sent only after a few seconds, longer for someone who needs longer to reach Undo. */
    private fun tick(deadline: Deadline) =
        held.hold(deadlineKey(deadline), undoMillis()) { send("deadline", deadlineFields(deadline)) }

    private fun takeOut(date: String, project: String) = held.hold(takeOutKey(date, project), undoMillis()) {
        // The laptop wants a mode here too; it means nothing.
        send("plan", planFields(date, project, "alone", null))
    }

    private fun check(action: String, fields: Map<String, Any?>) {
        endTest(action, fields) // at the tap, not after its Undo time
        val tap = heldCheck(action, fields, OffsetDateTime.now())
        checks[tap.id] = tap
        held.hold(tap.id, undoMillis()) { send(action, fields) }
    }

    private fun endTest(action: String, fields: Map<String, Any?>) {
        if (endsTest(action, fields, seen.state?.screen, taps, OffsetDateTime.now())) send("screen_off", emptyMap())
    }

    /** The VPN this app goes through has a Tailscale address. A mobile network can use the same range: only a VPN counts. */
    private fun onTailnet(): Boolean {
        val networks = getSystemService(ConnectivityManager::class.java)
        val active = networks.activeNetwork ?: return false
        if (networks.getNetworkCapabilities(active)?.hasTransport(NetworkCapabilities.TRANSPORT_VPN) != true) return false
        return networks.getLinkProperties(active)?.linkAddresses.orEmpty().any { isTailscale(it.address.address) }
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
        codeProblem(typed, seen.state?.keyCheck, locked = lock.why != null)?.let { return it }
        val new = keyFromCode(typed)!!
        val other = new != lock.key
        if (!secret.save(new)) return "The code could not be kept on this phone."
        lock.pairedWith(new)
        if (lock.why != null) ask()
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
}

/** The folder Anis picked, or where Syncthing puts it by itself. */
@SuppressLint("SdCardPath")
fun vaultFolder(context: Context) =
    File(context.getSharedPreferences("app", Context.MODE_PRIVATE).getString("folder", null) ?: "/storage/emulated/0/Hub")

/** One for the whole app: a page made anew stays open. */
private val lock = Handler(Looper.getMainLooper()).let { main ->
    Lock(SystemClock::elapsedRealtime, { run, millis -> main.postDelayed(run, millis) }, main::removeCallbacks)
}

private var tray: Attached? = null

/** One for the whole app: a picture in the making finds its field. Only the main thread asks. */
private fun attached(files: File) = tray ?: Tray(File(files, "pics")).let { store ->
    disk.execute { store.prune(System.currentTimeMillis()) }
    Attached(store, disk::execute, Handler(Looper.getMainLooper())).also { tray = it }
}

/** One thread for the whole app, so reads never overtake each other. */
val disk: ExecutorService = Executors.newSingleThreadExecutor()
private const val UNDO_MILLIS = 5_000
private const val TAKING = "taking"
private const val PHONE_STORAGE = "com.android.externalstorage.documents"
