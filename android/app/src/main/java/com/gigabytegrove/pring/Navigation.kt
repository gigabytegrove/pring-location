package com.gigabytegrove.pring

import android.app.Notification
import android.content.ComponentName
import android.content.Context
import android.os.SystemClock
import android.provider.Settings
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import org.json.JSONObject
import java.util.Calendar
import java.util.Locale

/**
 * What Google Maps, Waze or another navigation app says about the drive, read from its own notification.
 * Only apps in this list are ever looked at, and only the arrival time and distance are kept.
 */
object Navigation {
    val APPS = mapOf("com.google.android.apps.maps" to "Google Maps", "com.waze" to "Waze", "com.here.app.maps" to "HERE WeGo", "net.osmand" to "OsmAnd",
        "net.osmand.plus" to "OsmAnd", "app.organicmaps" to "Organic Maps", "com.sygic.aura" to "Sygic", "com.tomtom.gplay.navapp" to "TomTom")
    private const val GRACE = 45_000L; private const val STALE = 15 * 60_000L

    data class Reading(val eta: Long?, val left: Int?)
    private class Drive(val app: String, val since: Long, var at: Long, var reading: Reading, var goneAt: Long = 0)
    private var drive: Drive? = null

    fun allowed(c: Context) = Settings.Secure.getString(c.contentResolver, "enabled_notification_listeners").orEmpty().split(':')
        .any { ComponentName.unflattenFromString(it)?.packageName == c.packageName }

    private val HOURS = Regex("(\\d{1,2})\\s*(?:h|hr|hrs|hour|hours)\\b(?:\\.?\\s*(\\d{1,2})\\s*(?:m|min|mins|minutes)?\\b)?", RegexOption.IGNORE_CASE)
    private val MINUTES = Regex("(\\d{1,3})\\s*(?:min|mins|minutes)\\b", RegexOption.IGNORE_CASE)
    private val CLOCK = Regex("\\b(\\d{1,2}):(\\d{2})(?:\\s*([ap])\\.?\\s?m\\b)?", RegexOption.IGNORE_CASE)
    private val DISTANCE = Regex("(\\d+(?:[.,]\\d+)?)\\s*(mi|km|m|ft|yd)\\b", RegexOption.IGNORE_CASE)

    /** The line with the whole trip in it, such as "14 min · 5.2 mi · 8:41 AM ETA". Other lines are about the next turn and are skipped. */
    fun read(lines: List<String>, now: Long): Reading? {
        for (raw in lines) {
            val s = raw.replace('\u00a0', ' ').replace('\u202f', ' ')
            val clock = CLOCK.find(s); val hours = HOURS.find(s); val minutes = if (hours == null) MINUTES.find(s) else null
            val took = hours?.let { it.groupValues[1].toLong() * 60 + (it.groupValues[2].toLongOrNull() ?: 0) } ?: minutes?.groupValues?.get(1)?.toLong()
            val dist = DISTANCE.find(s)
            val whole = (took != null && (dist != null || clock != null)) || (clock != null && (dist != null || Regex("\\b(eta|arriv)", RegexOption.IGNORE_CASE).containsMatchIn(s)))
            if (!whole) continue
            val about = took?.let { now + it * 60_000 }
            val eta = clock?.let { nearest(it.groupValues[1].toInt(), it.groupValues[2].toInt(), it.groupValues[3].lowercase(Locale.ROOT), about, now) } ?: about
            val left = dist?.let { d -> d.groupValues[1].replace(',', '.').toDouble() * when (d.groupValues[2].lowercase(Locale.ROOT)) { "mi" -> 1609.34; "km" -> 1000.0; "ft" -> .3048; "yd" -> .9144; else -> 1.0 } }?.toInt()
            return Reading(eta, left)
        }
        return null
    }

    /** "8:41" can be morning or evening, today or tomorrow: the one that fits the time left, or else the next one. */
    private fun nearest(h: Int, m: Int, ap: String, about: Long?, now: Long): Long? {
        if (h > 23 || m > 59) return null
        val hoursOfDay = when { ap == "a" -> listOf(h % 12); ap == "p" -> listOf(h % 12 + 12); h in 1..12 -> listOf(h % 12, h % 12 + 12); else -> listOf(h) }
        val all = (-1..1).flatMap { d -> hoursOfDay.map { x -> Calendar.getInstance().apply { timeInMillis = now; add(Calendar.DATE, d); set(Calendar.HOUR_OF_DAY, x); set(Calendar.MINUTE, m); set(Calendar.SECOND, 0); set(Calendar.MILLISECOND, 0) }.timeInMillis } }
        return if (about != null) all.minByOrNull { kotlin.math.abs(it - about) } else all.filter { it > now - 60_000 }.minOrNull()
    }

    @Synchronized fun shown(pkg: String, lines: List<String>, navigating: Boolean, now: Long = System.currentTimeMillis(), up: Long = SystemClock.elapsedRealtime()): Boolean {
        val app = APPS[pkg] ?: return false
        val r = read(lines, now); if (r == null && !navigating) return false
        val d = drive
        if (d != null && d.app == app && (d.goneAt == 0L || up - d.goneAt < GRACE) && up - d.at < STALE) { d.at = up; d.goneAt = 0; if (r != null) d.reading = r; return false }
        drive = Drive(app, now, up, r ?: Reading(null, null)); return true
    }
    @Synchronized fun gone(pkg: String, up: Long = SystemClock.elapsedRealtime()) { drive?.let { if (it.app == APPS[pkg] && it.goneAt == 0L) it.goneAt = up } }
    @Synchronized fun clear() { drive = null }

    /** For the server, or null when nobody is being guided. A reroute removes the notification for a moment, so wait a little. */
    @Synchronized fun report(up: Long = SystemClock.elapsedRealtime()): JSONObject? {
        val d = drive?.takeIf { Engine.store.nav } ?: return null
        if ((d.goneAt != 0L && up - d.goneAt >= GRACE) || up - d.at >= STALE) { drive = null; return null }
        return JSONObject().put("app", d.app).put("since", d.since).apply { d.reading.eta?.let { put("eta", it) }; d.reading.left?.let { put("left_m", it) } }
    }
}

class NavigationListener : NotificationListenerService() {
    override fun onListenerConnected() { try { activeNotifications?.forEach(::look) } catch (_: SecurityException) { } }
    override fun onListenerDisconnected() = Navigation.clear()
    override fun onNotificationPosted(n: StatusBarNotification) = look(n)
    override fun onNotificationRemoved(n: StatusBarNotification) { if (n.isOngoing) Navigation.gone(n.packageName) }

    private fun look(n: StatusBarNotification) {
        if (n.packageName !in Navigation.APPS || !n.isOngoing) return
        val x = n.notification.extras
        val lines = listOf(Notification.EXTRA_SUB_TEXT, Notification.EXTRA_TEXT, Notification.EXTRA_BIG_TEXT, Notification.EXTRA_TITLE, Notification.EXTRA_INFO_TEXT, Notification.EXTRA_SUMMARY_TEXT)
            .mapNotNull { x.getCharSequence(it)?.toString() } + x.getCharSequenceArray(Notification.EXTRA_TEXT_LINES).orEmpty().map { it.toString() }
        if (Navigation.shown(n.packageName, lines, n.notification.category == Notification.CATEGORY_NAVIGATION)) Engine.handler.post { Engine.upload() }
    }
}
