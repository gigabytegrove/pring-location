package app.pring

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

    /** The server says which build it has, on every upload. */
    fun offered(app: JSONObject?) {
        val s = Engine.store
        waiting = app?.takeIf { it.optInt("code") > BuildConfig.VERSION_CODE }
        val code = waiting?.optInt("code") ?: 0
        if (code != s.updateCode) { s.updateCode = code; s.updateSeen = System.currentTimeMillis(); s.updateTries = 0; s.updateTried = 0 }
    }

    /** Only when it won't get in the way: the app is closed, nobody needs help, and not over and over after a failure. */
    fun ready(now: Long, metered: Boolean): Boolean {
        val s = Engine.store
        return waiting != null && s.config.optBoolean("auto_update", true) && Access.install(Engine.ctx) && Engine.visible == 0 &&
            s.sosId == null && Engine.alerts.isEmpty() && (!metered || now - s.updateSeen > 24 * HOUR) &&
            now - s.updateTried > (if (s.updateTries == 0) 0 else if (s.updateTries < 5) HOUR else 24 * HOUR)
    }

    fun consider(now: Boolean = false) = consider(System.currentTimeMillis(), now)
    private fun consider(now: Long, asked: Boolean) {
        val app = waiting ?: return
        if (!ready(now, !asked && Engine.ctx.getSystemService(ConnectivityManager::class.java).isActiveNetworkMetered) || !busy.compareAndSet(false, true)) return
        Engine.store.updateTried = now; Engine.store.updateTries++
        thread(name = "pring-update") {
            try { fetch(app)?.let { install(it, app.getInt("code")) } }
            catch (e: Exception) { Log.w(TAG, "Update failed; trying again later", e) }
            finally { busy.set(false) }
        }
    }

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
        if (Engine.visible > 0 || Engine.store.sosId != null || Engine.alerts.isNotEmpty()) { // something came up while downloading
            Engine.store.updateTried = 0; Engine.store.updateTries = 0; return
        }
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
        when (val st = i.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)) {
            PackageInstaller.STATUS_PENDING_USER_ACTION -> IntentCompat.getParcelableExtra(i, Intent.EXTRA_INTENT, Intent::class.java)?.let(Notify::update)
            PackageInstaller.STATUS_SUCCESS -> Unit
            PackageInstaller.STATUS_FAILURE_CONFLICT, PackageInstaller.STATUS_FAILURE_INCOMPATIBLE -> Notify.attention(c.getString(R.string.update_key))
            else -> Log.w("PringUpdate", "Android said $st: ${i.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE)}")
        }
    }
}
