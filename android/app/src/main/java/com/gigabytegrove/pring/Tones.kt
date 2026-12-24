package com.gigabytegrove.pring

import android.app.NotificationManager
import android.content.Context
import android.media.AudioAttributes
import android.media.MediaPlayer
import android.media.RingtoneManager
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.util.Log
import org.json.JSONArray
import org.json.JSONObject

/** Which sound each kind of alert makes on this phone. Every kind starts with its own, so they can be told apart without looking. */
object Tones {
    /** channel: how Android ranks the notification that plays it. Null: the app plays it itself, in a loop and on the alarm volume, so it can't be silent. */
    enum class Kind(val id: String, val title: Int, val about: Int, val usual: String, val channel: Int?) {
        PING("ping", R.string.k_ping, R.string.k_ping_about, "pring", NotificationManager.IMPORTANCE_HIGH),
        RING("ring", R.string.k_ring, R.string.k_ring_about, "bells", null),
        FIND("find", R.string.k_find, R.string.k_find_about, "whistle", null),
        MESSAGE("messages", R.string.ch_messages, R.string.k_message_about, "bubbles", NotificationManager.IMPORTANCE_HIGH),
        NEWS("news", R.string.k_news, R.string.k_news_about, "marimba", NotificationManager.IMPORTANCE_DEFAULT),
        CARE("care", R.string.k_care, R.string.k_care_about, "knock", NotificationManager.IMPORTANCE_DEFAULT),
        HELP("help", R.string.ch_help, R.string.k_help_about, "siren", null),
        CRASH("crash", R.string.k_crash, R.string.k_crash_about, "alarm", null),
    }
    const val SILENT = "silent"
    val own = linkedMapOf("pring" to R.string.t_pring, "doorbell" to R.string.t_doorbell, "marimba" to R.string.t_marimba, "bubbles" to R.string.t_bubbles, "bells" to R.string.t_bells,
        "harp" to R.string.t_harp, "knock" to R.string.t_knock, "sonar" to R.string.t_sonar, "whistle" to R.string.t_whistle, "horn" to R.string.t_horn, "alarm" to R.string.t_alarm, "siren" to R.string.t_siren)

    fun kind(id: String) = Kind.entries.firstOrNull { it.id == id }
    /** By name, not by number: the numbers change from one build to the next, and Android keeps the address. */
    fun uri(c: Context, tone: String): Uri? = when (tone) { SILENT -> null; in own -> Uri.parse("android.resource://${c.packageName}/raw/$tone"); else -> Uri.parse(tone) }

    /** Android has the last word on a notification's sound, as it can be changed in its settings too. */
    fun current(c: Context, k: Kind): String {
        val chosen = Engine.store.tone(k.id) ?: k.usual
        val ch = (if (k.channel == null) null else c.getSystemService(NotificationManager::class.java).getNotificationChannel(Notify.channel(k))) ?: return chosen
        val u = ch.sound ?: return SILENT
        return own.keys.firstOrNull { uri(c, it) == u } ?: u.toString()
    }

    fun set(c: Context, k: Kind, tone: String) {
        require(tone in own || (tone == SILENT && k.channel != null) || tone.startsWith("content://"))
        Engine.store.setTone(k.id, tone)
        if (k.channel != null) { Engine.store.setChannel(k.id, Engine.store.channel(k.id) + 1); Notify.channels(c) }
    }

    /** Can this app play it itself? Some phones keep sounds you added to yourself; those work for notifications only. */
    fun playable(c: Context, tone: String) = try { c.contentResolver.openAssetFileDescriptor(Uri.parse(tone), "r").use { it != null } } catch (_: Exception) { false }

    private fun name(c: Context, tone: String): String = when (tone) {
        SILENT -> c.getString(R.string.t_silent); in own -> c.getString(own.getValue(tone))
        else -> try { RingtoneManager.getRingtone(c, Uri.parse(tone))?.getTitle(c) } catch (_: Exception) { null } ?: c.getString(R.string.t_phone)
    }

    fun list(c: Context): JSONObject {
        val m = c.getSystemService(NotificationManager::class.java)
        return JSONObject().put("tones", JSONArray(own.map { (id, n) -> JSONObject().put("id", id).put("name", c.getString(n)) }))
            .put("kinds", JSONArray(Kind.entries.map { k -> val now = current(c, k)
                JSONObject().put("id", k.id).put("title", c.getString(k.title)).put("about", c.getString(k.about)).put("tone", now).put("name", name(c, now)).put("usual", k.usual)
                    .put("silent", k.channel != null).put("off", k.channel != null && m.getNotificationChannel(Notify.channel(k))?.importance == NotificationManager.IMPORTANCE_NONE) }))
    }

    private val main = Handler(Looper.getMainLooper())
    private var player: MediaPlayer? = null
    /** Lets someone hear a tone before choosing it, at the volume of music and videos. */
    fun preview(c: Context, tone: String) { main.post {
        hush(); val u = uri(c, tone) ?: return@post; val p = MediaPlayer()
        try {
            p.setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build())
            p.setDataSource(c, u); p.setOnCompletionListener { stopPreview() }; p.prepare(); p.start(); player = p; main.postDelayed(end, 8_000)
        } catch (e: Exception) { p.release(); Log.w("Pring", "Could not play $tone", e) }
    } }
    private val end = Runnable { hush() }
    fun stopPreview() { main.post { hush() } }
    private fun hush() { main.removeCallbacks(end); player?.release(); player = null }
}
