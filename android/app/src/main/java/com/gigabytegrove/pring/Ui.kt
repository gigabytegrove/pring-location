package com.gigabytegrove.pring

import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.util.Log
import com.android.apksig.ApkVerifier
import org.json.JSONObject
import java.io.File
import java.io.FileNotFoundException
import java.io.IOException
import java.io.InputStream
import java.security.MessageDigest
import java.util.zip.ZipFile

/**
 * The app's screens can be newer than the app itself. They are taken from a newer build of the app that the server offers,
 * after checking that it is signed with the same key as this one, and are used from then on. No installer, nothing to confirm.
 */
object Ui {
    /** What the screens can ask of this app. Raise it when adding an "app/..." request, and "needs" in version.json when the screens depend on it. */
    const val API = 2
    private const val LIMIT = 80L * 1024 * 1024
    private lateinit var root: File
    @Volatile private var dir: File? = null
    @Volatile var code = 0; private set
    @Volatile private var made = ""     // the fingerprint of the build they came from
    @Volatile var name = BuildConfig.VERSION_NAME; private set
    /** Someone asked for this update: show it at once instead of the next time the app opens. */
    @Volatile var hurry = false

    fun init(c: Context) {
        root = File(c.filesDir, "ui"); val s = Engine.store; val d = File(root, s.uiCode.toString())
        if (s.uiCode > BuildConfig.VERSION_CODE && File(d, "index.html").isFile) use(d, s.uiCode, s.uiMade) else { dir = null; code = 0; made = ""; name = BuildConfig.VERSION_NAME; root.deleteRecursively() }
    }
    private fun use(d: File, c: Int, m: String) { name = JSONObject(File(d, "version.json").readText()).getString("version"); made = m; code = c; dir = d }

    /** Nothing but the screens changed since this app was installed, so with them it is that newer version. */
    private val complete get() = dir != null && made == BuildConfig.NATIVE
    val build get() = if (complete) code else BuildConfig.VERSION_CODE
    val version get() = if (complete) "$name ($code)" else "${BuildConfig.VERSION_NAME} (${BuildConfig.VERSION_CODE})"

    fun open(c: Context, path: String): InputStream {
        val d = dir ?: return c.assets.open(path)
        val f = File(d, path).canonicalFile
        if (!f.path.startsWith(d.canonicalPath + File.separator) || !f.isFile) throw FileNotFoundException(path)
        return f.inputStream()
    }

    @androidx.annotation.VisibleForTesting
    var own: (Context) -> Set<String> = { c ->
        val pm = c.packageManager
        @Suppress("DEPRECATION") val certs = if (Build.VERSION.SDK_INT >= 28) pm.getPackageInfo(c.packageName, PackageManager.GET_SIGNING_CERTIFICATES).signingInfo?.apkContentsSigners
            else pm.getPackageInfo(c.packageName, PackageManager.GET_SIGNATURES).signatures
        certs.orEmpty().map { digest(it.toByteArray()) }.toSet()
    }
    private fun digest(b: ByteArray) = MessageDigest.getInstance("SHA-256").digest(b).joinToString("") { "%02x".format(it) }

    /** The same test Android's installer does: every byte covered by a signature from the key this app was signed with. */
    fun trusted(c: Context, apk: File): Boolean = try {
        val r = ApkVerifier.Builder(apk).setMinCheckedPlatformVersion(26).build().verify(); val mine = own(c)
        r.isVerified && mine.isNotEmpty() && r.signerCertificates.map { digest(it.encoded) }.toSet() == mine
    } catch (e: Exception) { Log.w("Pring", "Could not check the build's signature", e); false }

    /** Takes the screens out of a checked build. False when they need a newer app, or already failed on this phone. */
    fun adopt(apk: File, newCode: Int, from: String): Boolean {
        val s = Engine.store
        if (newCode <= maxOf(code, BuildConfig.VERSION_CODE) || newCode == s.uiBad) return newCode == code
        val tmp = File(root, "new").apply { deleteRecursively(); mkdirs() }; var total = 0L
        ZipFile(apk).use { z ->
            for (e in z.entries()) {
                if (e.isDirectory || !e.name.startsWith("assets/")) continue
                val f = File(tmp, e.name.removePrefix("assets/")).canonicalFile
                if (!f.path.startsWith(tmp.canonicalPath + File.separator)) throw IOException("Unsafe name in the build")
                f.parentFile!!.mkdirs()
                z.getInputStream(e).use { i -> f.outputStream().use { o -> total += i.copyTo(o) } }
                if (total > LIMIT) throw IOException("The build is too large")
            }
        }
        val v = File(tmp, "version.json").takeIf { it.isFile && File(tmp, "index.html").isFile && File(tmp, "app.js").isFile }?.let { JSONObject(it.readText()) }
        if (v == null || v.optInt("needs", Int.MAX_VALUE) > API) { tmp.deleteRecursively(); return false }
        val d = File(root, newCode.toString()).apply { deleteRecursively() }
        if (!tmp.renameTo(d)) throw IOException("Could not save the new screens")
        s.uiMade = from; s.uiCode = newCode; use(d, newCode, from)
        root.listFiles()?.filter { it != d }?.forEach { it.deleteRecursively() } // a page that is open has loaded its files already
        return true
    }

    /** They opened fine once, so they stay. */
    val proven get() = dir == null || Engine.store.uiGood == code
    fun works() { if (!proven) Engine.store.uiGood = code }
    /** They never came up: back to the ones packed into the app. */
    fun discard() { Log.w("Pring", "The new screens didn't open; using the old ones"); Engine.store.apply { uiBad = code; uiCode = 0 }; init(Engine.ctx) }
}
