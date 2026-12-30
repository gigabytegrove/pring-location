package com.gigabytegrove.pring

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.media.AudioAttributes
import android.media.MediaPlayer
import android.media.RingtoneManager
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.os.VibrationEffect
import android.os.Vibrator
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat

object Notify {
    const val TRACKING_ID = 1
    private const val ATTENTION_ID = 2
    private const val UPDATE_ID = 6
    const val TRACKING = "tracking"; private const val HELP = "help"; private const val STATUS = "status"
    private val c get() = Engine.ctx

    fun channels(c: Context) {
        val m = c.getSystemService(NotificationManager::class.java)
        m.createNotificationChannel(NotificationChannel(TRACKING, c.getString(R.string.ch_tracking), NotificationManager.IMPORTANCE_LOW).apply { setShowBadge(false) })
        for (k in Tones.Kind.entries) sounding(c, m, k)
        listOf("ping", "news", "messages").forEach(m::deleteNotificationChannel) // from before 1.8, all with the same sounds
        // Silent on purpose: Siren plays the alarm, looping, on the alarm volume.
        m.createNotificationChannel(NotificationChannel(HELP, c.getString(R.string.ch_help), NotificationManager.IMPORTANCE_HIGH).apply {
            setSound(null, null); lockscreenVisibility = Notification.VISIBILITY_PUBLIC; setBypassDnd(true)
        })
        m.createNotificationChannel(NotificationChannel(STATUS, c.getString(R.string.ch_status), NotificationManager.IMPORTANCE_DEFAULT))
    }

    fun channel(k: Tones.Kind) = "${k.id}.${Engine.store.channel(k.id)}"
    /** Android never lets an app change a channel's sound, so another sound means another channel. What the person set on the old one is kept. */
    private fun sounding(c: Context, m: NotificationManager, k: Tones.Kind) {
        val id = channel(k); if (k.channel == null || m.getNotificationChannel(id) != null) return
        val old = m.notificationChannels.filter { it.id == k.id || it.id.startsWith("${k.id}.") }
        m.createNotificationChannel(NotificationChannel(id, c.getString(k.title), old.lastOrNull()?.importance ?: k.channel).apply {
            description = c.getString(k.about)
            setSound(Tones.uri(c, Engine.store.tone(k.id) ?: k.usual), AudioAttributes.Builder().setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
                .setUsage(if (k == Tones.Kind.PING) AudioAttributes.USAGE_NOTIFICATION_RINGTONE else AudioAttributes.USAGE_NOTIFICATION).build())
            enableVibration(old.lastOrNull()?.shouldVibrate() ?: true)
            if (k == Tones.Kind.PING) vibrationPattern = longArrayOf(0, 250, 120, 250, 120, 500)
        })
        old.forEach { m.deleteNotificationChannel(it.id) }
    }

    private fun post(id: Int, tag: String?, n: Notification) = try { NotificationManagerCompat.from(c).notify(tag, id, n) } catch (e: SecurityException) { Log.w("Pring", "Notifications are not allowed", e) }
    private fun open(cls: Class<*>, code: Int, f: Intent.() -> Unit = {}) = PendingIntent.getActivity(c, code,
        Intent(c, cls).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK).apply(f), PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)

    /** Android's switch for just this notification. */
    fun trackingSettings(c: Context): Intent = Intent(android.provider.Settings.ACTION_CHANNEL_NOTIFICATION_SETTINGS)
        .putExtra(android.provider.Settings.EXTRA_APP_PACKAGE, c.packageName).putExtra(android.provider.Settings.EXTRA_CHANNEL_ID, TRACKING)

    /** Android demands one while sharing runs. It never changes, so it stays gone once swiped away, and a tap leads to turning it off for good. No buttons: they are too easy to hit while swiping. */
    fun tracking(): Notification = NotificationCompat.Builder(c, TRACKING).setSmallIcon(R.drawable.ic_notify)
        .setContentTitle(c.getString(R.string.sharing_title)).setContentText(c.getString(R.string.sharing_hide)).setOngoing(false).setOnlyAlertOnce(true).setSilent(true).setShowWhen(false)
        .setPriority(NotificationCompat.PRIORITY_MIN).setVisibility(NotificationCompat.VISIBILITY_SECRET)
        .setContentIntent(PendingIntent.getActivity(c, 15, trackingSettings(c).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK), PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE))
        .setForegroundServiceBehavior(NotificationCompat.FOREGROUND_SERVICE_DEFERRED).build()

    fun ping(id: String, from: String) {
        val ok = PendingIntent.getBroadcast(c, id.hashCode(), Intent(c, ReplyReceiver::class.java).setAction("ping").putExtra("id", id),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        post(3, id, NotificationCompat.Builder(c, channel(Tones.Kind.PING)).setSmallIcon(R.drawable.ic_notify).setContentTitle(c.getString(R.string.ping_title, from))
            .setContentText(c.getString(R.string.ping_text)).setPriority(NotificationCompat.PRIORITY_MAX).setCategory(NotificationCompat.CATEGORY_MESSAGE)
            .setAutoCancel(true).addAction(0, c.getString(R.string.im_ok), ok)
            .setContentIntent(open(MainActivity::class.java, id.hashCode()) { action = "ping:$id"; putExtra("ping", id) }).build())
    }
    private val WORRIES = setOf("missing", "speed", "low_battery", "quiet", "location_off")
    fun notice(n: org.json.JSONObject) {
        val name = n.getString("name"); val place = n.optString("place"); val value = n.optString("value")
        val time = android.text.format.DateUtils.formatDateTime(c, n.getLong("ts"), android.text.format.DateUtils.FORMAT_SHOW_TIME)
        val note = if (n.isNull("note")) "" else n.optString("note"); val at = if (n.isNull("place")) note else place
        fun clock(ms: String) = ms.toLongOrNull()?.let { android.text.format.DateUtils.formatDateTime(c, it, android.text.format.DateUtils.FORMAT_SHOW_TIME) }.orEmpty()
        var more = time; val kind = n.getString("kind")
        val text = when (kind) {
            "missing" -> c.getString(R.string.n_missing, name, at.ifEmpty { c.getString(R.string.somewhere) }, clock(value))
            "there" -> c.getString(R.string.n_there, name, at.ifEmpty { c.getString(R.string.somewhere) })
            "checkin" -> { more = listOf(if (n.isNull("place")) "" else place, note).filter { it.isNotEmpty() }.joinToString(". ").ifEmpty { time }; c.getString(R.string.n_checkin, name) }
            "trip" -> { if (!n.isNull("value")) more = c.getString(R.string.n_arriving, clock(value)); if (at.isEmpty()) c.getString(R.string.n_trip, name) else c.getString(R.string.n_trip_to, name, at) }
            "trip_end" -> if (at.isEmpty()) c.getString(R.string.n_arrived, name) else c.getString(R.string.n_arrive, name, at)
            "speed" -> c.getString(R.string.n_speed, name, (value.toDoubleOrNull() ?: 0.0).let { if (Engine.store.config.optString("units") == "metric") "${Math.round(it * 3.6)} km/h" else "${Math.round(it * 2.23694)} mph" })
            "arrive" -> c.getString(R.string.n_arrive, name, place); "leave" -> c.getString(R.string.n_leave, name, place)
            "low_battery" -> c.getString(R.string.n_battery, name, value); "quiet" -> c.getString(R.string.n_quiet, name)
            "location_off" -> c.getString(R.string.n_off, name); else -> return // from a newer server
        }
        post(7, n.getString("id"), NotificationCompat.Builder(c, channel(if (kind in WORRIES) Tones.Kind.CARE else Tones.Kind.NEWS)).setSmallIcon(R.drawable.ic_notify).setContentTitle(text).setContentText(more)
            .setSilent(n.optBoolean("quiet")) // a change to an alert that already sounded
            .setWhen(n.getLong("ts")).setShowWhen(true).setAutoCancel(true).setContentIntent(open(MainActivity::class.java, 1)).apply {
                // Home sick? One tap ends today's alerts about them, for everyone.
                if (kind == "missing") addAction(0, c.getString(R.string.off_today), PendingIntent.getBroadcast(c, 20_000 + n.getInt("user_id"), Intent(c, ReplyReceiver::class.java).setAction("off")
                    .putExtra("id", n.getString("id")).putExtra("person", n.getInt("user_id")), PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE))
            }.build())
    }
    /** They keep coming back to a spot without a name. Asked once for each spot. */
    fun suggest(g: org.json.JSONObject) {
        val id = g.getLong("id"); val at = if (g.isNull("address")) "" else g.optString("address")
        val text = c.getString(R.string.suggest_text)
        post(12, "$id", NotificationCompat.Builder(c, channel(Tones.Kind.NEWS)).setSmallIcon(R.drawable.ic_notify).setContentTitle(c.getString(R.string.suggest_title, g.getInt("visits")))
            .setContentText(text).setStyle(NotificationCompat.BigTextStyle().bigText(listOf(at, text).filter { it.isNotEmpty() }.joinToString("\n"))).setAutoCancel(true)
            .setContentIntent(open(MainActivity::class.java, 16) { action = "suggest:$id"; putExtra("suggest", id) })
            .addAction(0, c.getString(R.string.suggest_yes), open(MainActivity::class.java, 16) { action = "suggest:$id"; putExtra("suggest", id) })
            .addAction(0, c.getString(R.string.suggest_no), PendingIntent.getBroadcast(c, 17, Intent(c, ReplyReceiver::class.java).setAction("suggest:$id").putExtra("id", "$id"),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)).build())
    }
    fun suggestDone(id: Long) = NotificationManagerCompat.from(c).cancel("$id", 12)
    fun noticeDone(id: String) = NotificationManagerCompat.from(c).cancel(id, 7)

    fun message(m: org.json.JSONObject) {
        val from = m.getString("from_name")
        post(9, m.getString("id"), NotificationCompat.Builder(c, channel(Tones.Kind.MESSAGE)).setSmallIcon(R.drawable.ic_notify).setContentTitle(if (m.isNull("to_user")) c.getString(R.string.to_family, from) else from)
            .setContentText(m.getString("text")).setStyle(NotificationCompat.BigTextStyle().bigText(m.getString("text"))).setCategory(NotificationCompat.CATEGORY_MESSAGE)
            .setWhen(m.getLong("ts")).setShowWhen(true).setAutoCancel(true).setContentIntent(open(MainActivity::class.java, 12) { action = "messages:${m.getString("id")}"; putExtra("open", "messages"); if (!m.isNull("to_user") && !m.isNull("from_user")) putExtra("message_sender", m.getInt("from_user")) }).build())
    }
    fun messagesRead(ids: org.json.JSONArray) { val m = c.getSystemService(NotificationManager::class.java); for (i in 0 until ids.length()) m.cancel(ids.getLong(i).toString(), 9) }

    fun ring(r: Ring.Call) {
        val open = open(RingActivity::class.java, 13)
        post(10, null, NotificationCompat.Builder(c, HELP).setSmallIcon(R.drawable.ic_notify).setColor(c.getColor(R.color.sun)).setColorized(true)
            .setContentTitle(c.getString(if (r.message.isEmpty()) R.string.ring_find else R.string.ring_title, r.from)).setContentText(r.message.ifEmpty { c.getString(R.string.ring_tap) }).setOngoing(true)
            .setPriority(NotificationCompat.PRIORITY_MAX).setCategory(NotificationCompat.CATEGORY_CALL).setVisibility(NotificationCompat.VISIBILITY_PUBLIC)
            .addAction(0, c.getString(R.string.ring_ok), PendingIntent.getBroadcast(c, 14, Intent(c, ReplyReceiver::class.java).setAction("ring").putExtra("id", r.id), PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE))
            .setContentIntent(open).setFullScreenIntent(open, true).build())
        if (Engine.visible > 0) c.startActivity(Intent(c, RingActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }
    fun ringOver(r: Ring.Call, missed: Boolean) {
        NotificationManagerCompat.from(c).cancel(10)
        if (missed) post(11, r.id, NotificationCompat.Builder(c, channel(Tones.Kind.PING)).setSmallIcon(R.drawable.ic_notify).setContentTitle(c.getString(R.string.ring_missed, r.from)).setContentText(r.message)
            .setAutoCancel(true).setContentIntent(open(MainActivity::class.java, 1)).build())
    }

    fun crash() {
        val open = open(CrashActivity::class.java, 10)
        post(8, null, NotificationCompat.Builder(c, HELP).setSmallIcon(R.drawable.ic_notify).setColor(c.getColor(R.color.sos)).setColorized(true)
            .setContentTitle(c.getString(R.string.crash_title)).setContentText(c.getString(R.string.crash_short)).setOngoing(true)
            .setPriority(NotificationCompat.PRIORITY_MAX).setCategory(NotificationCompat.CATEGORY_ALARM).setVisibility(NotificationCompat.VISIBILITY_PUBLIC)
            .setContentIntent(open).setFullScreenIntent(open, true).build())
        if (Engine.visible > 0) c.startActivity(Intent(c, CrashActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }
    fun crashOver() = NotificationManagerCompat.from(c).cancel(8)

    fun pingDone(id: String) = NotificationManagerCompat.from(c).cancel(id, 3)

    private fun trouble(id: String, name: String) = c.getString(if (Engine.alerts.any { it.getString("id") == id && it.optString("reason") == "crash" }) R.string.may_have_crashed else R.string.needs_help, name)

    fun sos(id: String, name: String, quiet: Boolean = false) {
        val open = open(AlarmActivity::class.java, id.hashCode()) { putExtra("id", id) }
        val go = PendingIntent.getBroadcast(c, id.hashCode(), Intent(c, ReplyReceiver::class.java).setAction("sos").putExtra("id", id),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        post(4, id, NotificationCompat.Builder(c, HELP).setSmallIcon(R.drawable.ic_notify).setColor(c.getColor(R.color.sos)).setColorized(true)
            .setContentTitle(trouble(id, name)).setContentText(c.getString(R.string.needs_help_text)).setOngoing(true).setOnlyAlertOnce(true)
            .setPriority(NotificationCompat.PRIORITY_MAX).setCategory(NotificationCompat.CATEGORY_ALARM).setVisibility(NotificationCompat.VISIBILITY_PUBLIC)
            .setContentIntent(open).apply { if (!quiet) { setFullScreenIntent(open, true); addAction(0, c.getString(R.string.responding), go) } }.build())
    }
    fun quiet(id: String) { Engine.alerts.firstOrNull { it.getString("id") == id }?.let { sos(id, it.getString("name"), quiet = true) } }

    fun sosOver(id: String, name: String, by: String?) {
        NotificationManagerCompat.from(c).cancel(id, 4)
        post(5, id, NotificationCompat.Builder(c, STATUS).setSmallIcon(R.drawable.ic_notify).setAutoCancel(true)
            .setContentTitle(c.getString(R.string.help_over, name)).apply { if (by != null) setContentText(c.getString(R.string.help_over_by, by)) }
            .setContentIntent(open(MainActivity::class.java, 1)).build())
    }

    fun attention(text: String) = post(ATTENTION_ID, null, NotificationCompat.Builder(c, STATUS).setSmallIcon(R.drawable.ic_notify)
        .setContentTitle(c.getString(R.string.not_sharing)).setContentText(text).setStyle(NotificationCompat.BigTextStyle().bigText(text))
        .setAutoCancel(true).setContentIntent(open(MainActivity::class.java, 1)).build())
    /** Before Android 12, and whenever Android insists, installing takes one tap. */
    fun update(confirm: Intent) = post(UPDATE_ID, null, NotificationCompat.Builder(c, STATUS).setSmallIcon(R.drawable.ic_notify).setAutoCancel(true)
        .setContentTitle(c.getString(R.string.update_ready)).setContentText(c.getString(R.string.update_tap))
        .setContentIntent(PendingIntent.getActivity(c, 8, confirm.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK), PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)).build())
    /** For a phone that skipped that step of the setup. */
    fun allowUpdates() = post(UPDATE_ID, null, NotificationCompat.Builder(c, STATUS).setSmallIcon(R.drawable.ic_notify).setAutoCancel(true)
        .setContentTitle(c.getString(R.string.update_ready)).setContentText(c.getString(R.string.update_allow))
        .setContentIntent(PendingIntent.getActivity(c, 11, Intent(android.provider.Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${c.packageName}")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)).build())
    fun updated() = NotificationManagerCompat.from(c).cancel(UPDATE_ID)
    fun clearAttention() = NotificationManagerCompat.from(c).cancel(ATTENTION_ID)
}

/** The looping alarm for someone else's call for help. */
object Siren : Looping("siren", 5 * 60_000L)
/** Its friendlier sister, for urgent pings and lost phones. Ring.kt decides when it stops. */
object Ringer : Looping("bells", Ring.MAX + 10_000)

/** Uses the alarm volume, so it sounds in silent mode. */
open class Looping(private val fallback: String, private val limit: Long) {
    private val main = Handler(Looper.getMainLooper())
    private var player: MediaPlayer? = null
    private var buzz: Vibrator? = null
    private val stopper = Runnable { halt() }
    private val attrs = AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ALARM).setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build()

    fun start(c: Context, k: Tones.Kind) { main.post {
        if (buzz != null) return@post
        @Suppress("DEPRECATION")
        buzz = (c.getSystemService(Context.VIBRATOR_SERVICE) as Vibrator).also { it.vibrate(VibrationEffect.createWaveform(longArrayOf(0, 700, 300), 0), attrs) }
        Tones.stopPreview()
        // A sound from the phone can disappear. An alarm has to sound anyway.
        for (uri in listOf(Tones.uri(c, Tones.current(c, k)), Tones.uri(c, fallback), RingtoneManager.getDefaultUri(RingtoneManager.TYPE_ALARM))) {
            val p = MediaPlayer()
            try { p.setAudioAttributes(attrs); p.setDataSource(c, uri ?: continue); p.isLooping = true; p.prepare(); p.start(); player = p; break }
            catch (e: Exception) { p.release(); Log.e("Pring", "Could not play $uri", e) }
        }
        main.postDelayed(stopper, limit)
    } }
    fun stop() { main.post { halt() } }
    private fun halt() { main.removeCallbacks(stopper); player?.release(); player = null; buzz?.cancel(); buzz = null }
}

class ReplyReceiver : BroadcastReceiver() {
    override fun onReceive(c: Context, i: Intent) {
        val id = i.getStringExtra("id") ?: return
        if (i.action?.startsWith("suggest:") == true) { Notify.suggestDone(id.toLong()); Engine.noPlace(id.toLong()) }
        when (i.action) {
            "ping" -> { Notify.pingDone(id); Engine.answerPing(id) }
            "sos" -> Engine.silence(id, responding = true)
            "ring" -> Ring.answer()
            "off" -> { Notify.noticeDone(id); Engine.offToday(i.getIntExtra("person", 0)) }
        }
        val done = goAsync()
        Engine.handler.post { done.finish() }
    }
}
