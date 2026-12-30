package com.gigabytegrove.pring

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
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
 * Keeps this app current from the person's own server. New screens go into use by themselves, see Ui.kt. Only a change to the app
 * underneath goes through Android's installer, which may be silent on eligible Android 12 and newer devices.
 */
object Updater {
    private const val TAG = "PringUpdate"
    private const val HOUR = 3_600_000L
    @Volatile var waiting: JSONObject? = null; private set
    private val busy = AtomicBoolean()
    @Volatile private var stage: String? = null
    @Volatile private var byHand = false
    /** Someone asked for it, here or on the server: don't wait for the app to be closed. */
    val forced get() = byHand || (waiting?.optLong("force") ?: 0L) != 0L
    private fun file(code: Int) = File(Engine.ctx.cacheDir, "update-$code.apk")
    /** What is left of this update needs Android's installer, which isn't allowed yet. */
    val needsLeave get() = fetched() && !Access.install(Engine.ctx)
    private fun fetched() = waiting?.let { file(it.optInt("code")).isFile } == true

    /** The server says which build it has, on every upload. */
    fun offered(app: JSONObject?) {
        val s = Engine.store
        waiting = app?.takeIf { it.optInt("code") > Ui.build }
        if (app == null) return // not built yet, or being built right now
        val code = waiting?.optInt("code") ?: 0
        if (code != s.updateCode) {
            s.updateCode = code; again()
            Engine.ctx.cacheDir.listFiles { f -> f.name.startsWith("update") && f.name != "update-$code.apk" }?.forEach { it.delete() }
        }
        val ask = waiting?.optLong("force") ?: 0L
        if (ask != 0L && ask != s.updateAsk) { s.updateAsk = ask; again(); if (fetched() && !policyBlocked() && !Access.install(Engine.ctx)) Notify.allowUpdates() }
    }
    private fun again() { Engine.store.apply { updateTries = 0; updateTried = 0; updateEnd = "" } }

    private fun emergency() = Engine.store.sosId != null || Engine.alerts.isNotEmpty() || Crash.until != 0L
    private fun off() = !forced && !Engine.store.config.optBoolean("auto_update", true)
    /** What keeps Android's installer waiting, or null. A call for help always comes first. */
    fun policyBlocked(): Boolean {
        val u = Engine.ctx.getSystemService(android.os.UserManager::class.java)
        return u.hasUserRestriction(android.os.UserManager.DISALLOW_INSTALL_UNKNOWN_SOURCES) ||
            u.hasUserRestriction(android.os.UserManager.DISALLOW_INSTALL_UNKNOWN_SOURCES_GLOBALLY) ||
            u.hasUserRestriction(android.os.UserManager.DISALLOW_INSTALL_APPS)
    }
    private fun blocker(): String? = when {
        policyBlocked() -> "policy"
        !Access.install(Engine.ctx) -> "permission"
        emergency() -> "sos"; off() -> "off"; !forced && Engine.visible > 0 -> "open"; else -> null
    }

    /** Downloading, and changing the screens, disturbs nobody. Installing has to pick its moment. Neither goes on over and over after a failure. */
    fun ready(now: Long): Boolean {
        val s = Engine.store
        return waiting != null && s.updateEnd != "confirm" && (if (fetched()) blocker() == null else !emergency() && !off()) &&
            now - s.updateTried > (if (s.updateTries == 0) 0 else if (s.updateTries < 5) HOUR else 24 * HOUR)
    }

    /** For the management page: why this phone still runs an older build. */
    fun report(): JSONObject {
        val end = Engine.store.updateEnd
        val why = if (waiting == null) "current" else stage ?: (if (fetched()) blocker() else if (off()) "off" else null).let { b ->
            if (b == "permission" || b == "policy" || b == "sos" || end.isEmpty()) b ?: "soon" else end.substringBefore(':') }
        return JSONObject().put("state", why).put("note", if (why == "failed") end.substringAfter(':').take(300) else "")
    }

    /** "Update now" on this phone. Runs on the engine thread. */
    fun insist() { byHand = true; again(); consider() }

    fun consider() {
        val app = waiting ?: return; val now = System.currentTimeMillis()
        if (!ready(now) || !busy.compareAndSet(false, true)) return
        Engine.store.apply { updateTried = now; updateTries++; updateEnd = "" }
        Awake.during(5 * 60_000)
        thread(name = "pring-update") {
            try { update(app) }
            catch (e: Exception) { Log.w(TAG, "Update failed; trying again later", e); ended("failed:${e.message ?: e.javaClass.simpleName}") }
            finally { byHand = false; busy.set(false) }
        }
    }

    @androidx.annotation.VisibleForTesting
    fun update(app: JSONObject) {
        val code = app.getInt("code"); val made = app.optString("native")
        if (!file(code).isFile) {
            at("downloading")
            val f = fetch(app) ?: return ended("failed:The download was damaged")
            if (!Ui.trusted(Engine.ctx, f)) { f.delete(); throw IOException("It was signed with a different key") }
            Ui.hurry = forced; Ui.adopt(f, code, made)
        }
        val f = file(code)
        if (Ui.build >= code) { f.delete(); waiting = null; again(); at(null); return } // the app underneath is the same: done
        when (blocker()) {
            null -> install(f, code)
            "policy" -> { again(); at(null) }
            "permission" -> { again(); at(null); Notify.allowUpdates() }
            else -> { again(); at(null) } // goes on by itself once it can
        }
    }
    private fun at(s: String?) { stage = s; Engine.handler.post { Engine.upload() } }
    fun ended(how: String) { Engine.store.updateEnd = how; at(null) }

    /** Downloads the build and keeps it only if it is exactly the one the server described. */
    fun fetch(app: JSONObject): File? {
        val done = file(app.getInt("code")); val f = File(done.path + ".part"); val size = app.getLong("size")
        val req = Request.Builder().url("${Engine.store.server}/download/pring.apk?v=${app.getInt("code")}").build()
        val sum = MessageDigest.getInstance("SHA-256"); var got = 0L
        Net.http.newBuilder().callTimeout(15, TimeUnit.MINUTES).build().newCall(req).execute().use { r ->
            if (!r.isSuccessful) throw IOException("The server answered ${r.code}")
            f.outputStream().use { out ->
                val buf = ByteArray(65536); val src = r.body!!.byteStream()
                while (got <= size) { val n = src.read(buf); if (n < 0) break; sum.update(buf, 0, n); out.write(buf, 0, n); got += n }
            }
        }
        if (got == size && sum.digest().joinToString("") { "%02x".format(it) } == app.getString("sha256") && f.renameTo(done)) return done
        Log.w(TAG, "The download doesn't match what the server announced"); f.delete()
        return null
    }

    private fun install(f: File, code: Int) {
        val c = Engine.ctx
        if (!Ui.trusted(c, f)) { f.delete(); throw IOException("It was signed with a different key") }
        val info = c.packageManager.getPackageArchiveInfo(f.path, 0)
        @Suppress("DEPRECATION")
        if (info?.packageName != c.packageName || info.versionCode != code) { f.delete(); throw IOException("That isn't a newer build of this app") }
        at("installing")
        val pi = c.packageManager.packageInstaller
        pi.mySessions.forEach { try { pi.abandonSession(it.sessionId) } catch (_: SecurityException) { } }
        val p = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL).apply {
            setAppPackageName(c.packageName); setSize(f.length())
            if (Build.VERSION.SDK_INT >= 31) setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED)
            if (Build.VERSION.SDK_INT >= 33) setPackageSource(PackageInstaller.PACKAGE_SOURCE_DOWNLOADED_FILE)
        }
        pi.openSession(pi.createSession(p)).use { s ->
            s.openWrite("pring", 0, f.length()).use { out -> f.inputStream().use { it.copyTo(out) }; s.fsync(out) }
            val flags = PendingIntent.FLAG_UPDATE_CURRENT or (if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0) // the system fills in the result
            s.commit(PendingIntent.getBroadcast(c, 9, Intent(c, UpdateReceiver::class.java), flags).intentSender)
        }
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
