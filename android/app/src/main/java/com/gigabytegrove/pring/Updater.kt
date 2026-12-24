package com.gigabytegrove.pring

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.net.ConnectivityManager
import android.os.Build
import android.util.Log
import androidx.core.content.IntentCompat
import okhttp3.Request
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.security.MessageDigest
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.concurrent.thread

/**
 * Installs new builds of this app from the person's own server. Android itself refuses any build that isn't signed with
 * the same key as this one, so a stranger can't push an app this way. Silent on Android 12 and newer; one tap before that.
 */
object Updater {
    private const val TAG = "PringUpdate"
    private const val HOUR = 3_600_000L
    @Volatile var waiting: JSONObject? = null; private set
    private val busy = AtomicBoolean()
    @Volatile private var stage: String? = null
    @Volatile private var byHand = false
    /** Someone asked for it, here or on the server: don't wait for Wi-Fi or for the app to be closed. */
    val forced get() = byHand || (waiting?.optLong("force") ?: 0L) != 0L

    /** The server says which build it has, on every upload. */
    fun offered(app: JSONObject?) {
        val s = Engine.store
        waiting = app?.takeIf { it.optInt("code") > BuildConfig.VERSION_CODE }
        if (app == null) return // not built yet, or being built right now
        val code = waiting?.optInt("code") ?: 0
        if (code != s.updateCode) {
            // The day of waiting for Wi-Fi counts from when this phone fell behind, not from each newer build.
            if (s.updateCode <= BuildConfig.VERSION_CODE) s.updateSeen = System.currentTimeMillis()
            s.updateCode = code; again()
            if (code != 0 && s.config.optBoolean("auto_update", true) && !Access.install(Engine.ctx)) Notify.allowUpdates()
        }
        val ask = waiting?.optLong("force") ?: 0L
        if (ask != 0L && ask != s.updateAsk) { s.updateAsk = ask; again(); if (!Access.install(Engine.ctx)) Notify.allowUpdates() }
    }
    private fun again() { Engine.store.apply { updateTries = 0; updateTried = 0; updateEnd = "" } }

    /** What stands in the way, or null. A call for help always comes first. */
    private fun blocker(now: Long, metered: Boolean): String? {
        val s = Engine.store
        return when {
            !Access.install(Engine.ctx) -> "permission"
            s.sosId != null || Engine.alerts.isNotEmpty() || Crash.until != 0L -> "sos"
            forced -> null
            !s.config.optBoolean("auto_update", true) -> "off"
            Engine.visible > 0 -> "open"
            metered && now - s.updateSeen <= 24 * HOUR -> "wifi"
            else -> null
        }
    }

    /** Also not over and over after a failure. */
    fun ready(now: Long, metered: Boolean): Boolean {
        val s = Engine.store
        return waiting != null && blocker(now, metered) == null &&
            now - s.updateTried > (if (s.updateTries == 0) 0 else if (s.updateTries < 5) HOUR else 24 * HOUR)
    }
    private fun metered() = Engine.ctx.getSystemService(ConnectivityManager::class.java).isActiveNetworkMetered

    /** For the management page: why this phone still runs an older build. */
    fun report(): JSONObject {
        val end = Engine.store.updateEnd
        val why = if (waiting == null) "current" else stage ?: blocker(System.currentTimeMillis(), metered()).let { b ->
            if (b == "permission" || b == "sos" || end.isEmpty()) b ?: "soon" else end.substringBefore(':') }
        return JSONObject().put("state", why).put("note", if (why == "failed") end.substringAfter(':').take(300) else "")
    }

    /** "Update now" on this phone. Runs on the engine thread. */
    fun insist() { byHand = true; again(); consider() }

    fun consider() {
        val app = waiting ?: return; val now = System.currentTimeMillis()
        if (!ready(now, metered()) || !busy.compareAndSet(false, true)) return
        Engine.store.apply { updateTried = now; updateTries++; updateEnd = "" }
        thread(name = "pring-update") {
            try { at("downloading"); val f = fetch(app); if (f != null) install(f, app.getInt("code")) else ended("failed:The download was damaged") }
            catch (e: Exception) { Log.w(TAG, "Update failed; trying again later", e); ended("failed:${e.message ?: e.javaClass.simpleName}") }
            finally { byHand = false; busy.set(false) }
        }
    }
    private fun at(s: String?) { stage = s; Engine.handler.post { Engine.upload() } }
    fun ended(how: String) { Engine.store.updateEnd = how; at(null) }

    /** Downloads the build and keeps it only if it is exactly the one the server described. */
    fun fetch(app: JSONObject): File? {
        val f = File(Engine.ctx.cacheDir, "update.apk"); val size = app.getLong("size")
        val req = Request.Builder().url("${Engine.store.server}/download/pring.apk?v=${app.getInt("code")}").build()
        val sum = MessageDigest.getInstance("SHA-256"); var got = 0L
        Net.http.newBuilder().callTimeout(15, TimeUnit.MINUTES).build().newCall(req).execute().use { r ->
            if (!r.isSuccessful) throw IOException("The server answered ${r.code}")
            f.outputStream().use { out ->
                val buf = ByteArray(65536); val src = r.body!!.byteStream()
                while (got <= size) { val n = src.read(buf); if (n < 0) break; sum.update(buf, 0, n); out.write(buf, 0, n); got += n }
            }
        }
        if (got == size && sum.digest().joinToString("") { "%02x".format(it) } == app.getString("sha256")) return f
        Log.w(TAG, "The download doesn't match what the server announced"); f.delete()
        return null
    }

    private fun install(f: File, code: Int) {
        val c = Engine.ctx
        val info = c.packageManager.getPackageArchiveInfo(f.path, 0)
        @Suppress("DEPRECATION")
        if (info?.packageName != c.packageName || info.versionCode != code) { f.delete(); throw IOException("That isn't a newer build of this app") }
        if (blocker(System.currentTimeMillis(), false) != null) { again(); at(null); return } // something came up while downloading
        at("installing")
        val pi = c.packageManager.packageInstaller
        pi.mySessions.forEach { try { pi.abandonSession(it.sessionId) } catch (_: SecurityException) { } }
        val p = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL).apply {
            setAppPackageName(c.packageName); setSize(f.length())
            if (Build.VERSION.SDK_INT >= 31) setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED)
        }
        pi.openSession(pi.createSession(p)).use { s ->
            s.openWrite("pring", 0, f.length()).use { out -> f.inputStream().use { it.copyTo(out) }; s.fsync(out) }
            val flags = PendingIntent.FLAG_UPDATE_CURRENT or (if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0) // the system fills in the result
            s.commit(PendingIntent.getBroadcast(c, 9, Intent(c, UpdateReceiver::class.java), flags).intentSender)
        }
        f.delete()
    }
}

/** Android's answer. After a silent update this process is replaced and BootReceiver starts sharing again. */
class UpdateReceiver : BroadcastReceiver() {
    override fun onReceive(c: Context, i: Intent) {
        val said = i.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE).orEmpty()
        val why = when (i.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)) {
            PackageInstaller.STATUS_SUCCESS -> return
            PackageInstaller.STATUS_PENDING_USER_ACTION -> {
                IntentCompat.getParcelableExtra(i, Intent.EXTRA_INTENT, Intent::class.java)?.let {
                    Notify.update(it); if (Engine.visible > 0) c.startActivity(it.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
                Updater.ended("confirm"); return
            }
            PackageInstaller.STATUS_FAILURE_CONFLICT, PackageInstaller.STATUS_FAILURE_INCOMPATIBLE -> { Notify.attention(c.getString(R.string.update_key)); "It was signed with a different key" }
            PackageInstaller.STATUS_FAILURE_BLOCKED -> "Android or a security app on the phone blocked it"
            PackageInstaller.STATUS_FAILURE_ABORTED -> "It was cancelled on the phone"
            PackageInstaller.STATUS_FAILURE_STORAGE -> "The phone is out of storage"
            else -> "Android refused it"
        }
        Log.w("PringUpdate", "$why: $said")
        Updater.ended("failed:" + if (said.isEmpty()) why else "$why ($said)")
    }
}
