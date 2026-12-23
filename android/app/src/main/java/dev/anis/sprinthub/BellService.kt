package dev.anis.sprinthub

import android.annotation.SuppressLint
import android.app.AlarmManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.FileObserver
import android.os.Handler
import android.os.Looper
import androidx.core.content.edit
import java.io.File
import java.time.OffsetDateTime

/**
 * Watches the vault while the app is closed, and tells what is new. A service with a fixed notification and not a check
 * every 15 minutes: Android allows no shorter interval and stretches it on a phone that lies still, and a question
 * should be there within a minute. It holds no wake lock: it sleeps until Syncthing writes, when the phone is awake.
 *
 * Android can still stop it: *Stop* in the list of active apps, *Force stop*, or a maker's battery saver. It comes back
 * when the app is opened, and after a restart of the phone except after *Force stop*. Without Syncthing it sees nothing.
 */
class BellService : Service() {
    private val main = Handler(Looper.getMainLooper())
    private var observer: FileObserver? = null // only the disk thread touches it
    private val again = Runnable { watch() }

    @Volatile private var over = false

    private val prefs by lazy { getSharedPreferences(BELLS, MODE_PRIVATE) }
    private val shade by lazy { getSystemService(NotificationManager::class.java) }

    override fun onBind(intent: Intent?) = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        channels()
        try {
            startForeground(1, fixed())
        } catch (_: IllegalStateException) {
            // Android does not let it start from the background now. Opening the app starts it.
            stopSelf()
            return START_NOT_STICKY
        }
        intent?.getStringExtra(MUTE)?.let { id -> Bells.of(prefs).let { if (id !in it.muted) it.turned(id).save(prefs) } }
        if (!Bells.of(prefs).on) {
            shade.cancelAll()
            stopSelf()
            return START_NOT_STICKY
        }
        watch()
        val evening = nextEvening(OffsetDateTime.now()).toInstant().toEpochMilli()
        getSystemService(AlarmManager::class.java).setAndAllowWhileIdle(
            AlarmManager.RTC_WAKEUP,
            evening,
            PendingIntent.getService(this, 0, Intent(this, BellService::class.java), FIXED),
        )
        return START_STICKY
    }

    override fun onDestroy() {
        over = true
        main.removeCallbacks(again)
        disk.execute {
            observer?.stopWatching()
            observer = null
        }
        super.onDestroy()
    }

    private fun watch(): Unit = disk.execute {
        observer?.stopWatching()
        observer = null
        if (over) return@execute
        val vault = Vault(vaultFolder(this), File(filesDir, "state.json"))
        observer = watchPhone(vault.phone) {
            main.removeCallbacks(again)
            main.postDelayed(again, 200)
        }
        look(vault)
    }

    private fun look(vault: Vault) {
        val seen = vault.read()
        // A file that cannot be read is no news, and nothing is gone because of it.
        val state = seen.state?.takeIf { seen.trouble == null } ?: return
        val bells = Bells.of(prefs)
        if (!bells.on) return
        val told = prefs.getStringSet(TOLD, null)?.toSet()
        val ring = ring(state, Outbox(File(filesDir, "outbox")).all(), bells, told, OffsetDateTime.now())
        val (stay, gone) = shade.activeNotifications.filter { it.id == NOTICE }.partition { it.tag in ring.stay }
        for (old in gone) shade.cancel(old.tag, NOTICE)
        for (notice in ring.post) shade.notify(notice.tag, NOTICE, shown(notice))
        if (ring.post.isNotEmpty()) shade.notify(GROUP, bundle()) else if (stay.isEmpty()) shade.cancel(GROUP)
        if (ring.told != told) prefs.edit { putStringSet(TOLD, ring.told) }
    }

    private fun channels() = shade.createNotificationChannels(
        listOf(
            NotificationChannel("news", "News from the laptop", NotificationManager.IMPORTANCE_HIGH),
            NotificationChannel("watch", "Watches for news", NotificationManager.IMPORTANCE_LOW).apply { setShowBadge(false) },
        ),
    )

    private fun fixed() = Notification.Builder(this, "watch")
        .setSmallIcon(R.drawable.bell)
        .setContentTitle("Watches for news from the laptop")
        .setContentIntent(open(null))
        .setOngoing(true)
        .build()

    /** Around two or more. Without it Android makes its own, and a tap on that opens no page. */
    private fun bundle() = Notification.Builder(this, "news")
        .setSmallIcon(R.drawable.bell)
        .setContentTitle("News from the laptop")
        .setContentIntent(open(LIST))
        .setGroup("news")
        .setGroupSummary(true)
        .setGroupAlertBehavior(Notification.GROUP_ALERT_CHILDREN)
        .build()

    private fun shown(notice: Notice): Notification {
        val locked = Notification.Builder(this, "news").setSmallIcon(R.drawable.bell).setContentTitle(notice.title).build()
        val mutes = listOfNotNull(
            notice.step?.let { it to "${notice.project}/$it" },
            notice.project?.let { it to it },
        )
        return Notification.Builder(this, "news")
            .setSmallIcon(R.drawable.bell)
            .setContentTitle(notice.title)
            .setContentText(notice.text)
            .setContentIntent(open(notice.place))
            .setGroup("news")
            .setVisibility(Notification.VISIBILITY_PRIVATE)
            .setPublicVersion(locked)
            .apply { for ((name, id) in mutes) addAction(Notification.Action.Builder(null, "Mute $name", mute(id)).build()) }
            .build()
    }

    /** The identifier keeps two of them apart: Android does not look at the extras. */
    private fun open(place: String?) = PendingIntent.getActivity(
        this,
        0,
        Intent(this, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
            .setIdentifier(place)
            .putExtra(PLACE, place),
        FIXED,
    )

    private fun mute(id: String) = PendingIntent.getForegroundService(
        this,
        0,
        Intent(this, BellService::class.java).setIdentifier(id).putExtra(MUTE, id),
        FIXED,
    )

    companion object {
        const val PLACE = "place"
        private const val MUTE = "mute"
        private const val NOTICE = 2
        private const val GROUP = 3
        private const val FIXED = PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT

        /** Starts it, or lets it look again: the switches, the taps or the folder changed. */
        fun look(context: Context) {
            if (!Bells.of(context.getSharedPreferences(BELLS, Context.MODE_PRIVATE)).on) {
                context.stopService(Intent(context, BellService::class.java))
                context.getSystemService(NotificationManager::class.java).cancelAll()
                return
            }
            try {
                context.startForegroundService(Intent(context, BellService::class.java))
            } catch (_: IllegalStateException) {
                // Not from the background. Opening the app starts it.
            }
        }
    }
}

/** After a restart of the phone, and after an update of the app. */
class BootReceiver : BroadcastReceiver() {
    @SuppressLint("UnsafeProtectedBroadcastReceiver") // it does the same whoever asks
    override fun onReceive(context: Context, intent: Intent) = BellService.look(context)
}
