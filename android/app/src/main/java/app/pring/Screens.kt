package app.pring

import android.Manifest
import android.annotation.SuppressLint
import android.content.ActivityNotFoundException
import android.content.Intent
import android.graphics.Bitmap
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.view.View
import android.view.WindowManager
import android.webkit.CookieManager
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.activity.OnBackPressedCallback
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts.RequestMultiplePermissions
import androidx.activity.result.contract.ActivityResultContracts.RequestPermission
import androidx.appcompat.app.AppCompatActivity
import androidx.core.net.toUri
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.isVisible
import androidx.core.view.updatePadding
import app.pring.databinding.*
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import org.json.JSONObject
import java.io.IOException
import kotlin.concurrent.thread

abstract class Screen : AppCompatActivity() {
    /** Keeps content clear of the status bar, camera cutout and keyboard. */
    protected fun show(root: View) {
        enableEdgeToEdge(); setContentView(root)
        ViewCompat.setOnApplyWindowInsetsListener(root) { v, i ->
            val b = i.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout() or WindowInsetsCompat.Type.ime())
            v.updatePadding(b.left, b.top, b.right, b.bottom); WindowInsetsCompat.CONSUMED
        }
    }
    private val watcher: () -> Unit = { if (!isDestroyed) draw() }
    protected open fun draw() = Unit
    override fun onStart() { super.onStart(); Engine.watch(watcher); draw() }
    override fun onStop() { super.onStop(); Engine.unwatch(watcher) }
    protected fun view(uri: Uri) = try { startActivity(Intent(Intent.ACTION_VIEW, uri)); true } catch (_: ActivityNotFoundException) { false }
}

/** The map, with one always-visible button to call for help. */
class MainActivity : Screen() {
    private lateinit var b: ActivityMainBinding
    private var loaded = false

    override fun onCreate(s: Bundle?) {
        super.onCreate(s)
        if (!Engine.store.paired) { startActivity(Intent(this, PairActivity::class.java)); finish(); return }
        b = ActivityMainBinding.inflate(layoutInflater); show(b.root)
        b.help.setOnClickListener { help() }
        b.status.setOnClickListener { startActivity(Intent(this, PhoneActivity::class.java)) }
        b.retry.setOnClickListener { load() }
        setUpWeb(); load()
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() { if (b.web.canGoBack()) b.web.goBack() else moveTaskToBack(true) }
        })
        handle(intent)
    }

    override fun onNewIntent(i: Intent) { super.onNewIntent(i); handle(i) }

    private fun handle(i: Intent) {
        i.getStringExtra("ping")?.let { Notify.pingDone(it); Engine.answerPing(it); i.removeExtra("ping") }
        if (i.action == ASK_HELP) { i.action = null; help() }
    }

    override fun onStart() {
        super.onStart()
        if (!Engine.store.paired) return
        TrackerService.start(this, visible = true)
        if (::b.isInitialized && !loaded) load()
    }

    override fun draw() {
        if (!::b.isInitialized) return
        if (!Engine.store.paired) { startActivity(Intent(this, PairActivity::class.java)); finish(); return }
        val blocked = !Access.all(this)
        b.status.text = if (blocked) getString(R.string.finish_setup) else TrackerService.statusText(this)
        b.status.setTextColor(getColor(if (blocked || Engine.lastError != null) R.color.sos_text else R.color.ink))
        b.help.setText(if (Engine.store.sosId != null) R.string.help_active_short else R.string.call_for_help)
    }

    /** One button, one confirmation. */
    private fun help() {
        if (Engine.store.sosId != null) { startActivity(Intent(this, SosActivity::class.java)); return }
        MaterialAlertDialogBuilder(this).setTitle(R.string.help_title).setMessage(R.string.help_message)
            .setPositiveButton(R.string.call_for_help) { _, _ -> Engine.callForHelp(); startActivity(Intent(this, SosActivity::class.java)) }
            .setNegativeButton(R.string.cancel, null).show()
    }

    @SuppressLint("SetJavaScriptEnabled") // only this person's own server is ever loaded
    private fun setUpWeb() {
        val home = Engine.store.server!!.toUri()
        b.web.settings.apply { javaScriptEnabled = true; domStorageEnabled = true; allowFileAccess = false; allowContentAccess = false }
        b.web.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(v: WebView, r: WebResourceRequest): Boolean {
                val u = r.url
                if (u.scheme == home.scheme && u.authority == home.authority) return false
                if (u.scheme == "https") view(u)
                return true
            }
            override fun onPageStarted(v: WebView, url: String?, icon: Bitmap?) { b.web.isVisible = true; b.failed.isVisible = false }
            override fun onReceivedError(v: WebView, r: WebResourceRequest, e: WebResourceError) { if (r.isForMainFrame) failed(getString(R.string.no_server)) }
        }
    }

    private fun failed(why: String) { loaded = false; b.web.isVisible = false; b.failed.isVisible = true; b.failedText.text = why }

    private fun load() {
        loaded = true
        val server = Engine.store.server ?: return; val token = Engine.store.token
        thread {
            try {
                val cookie = Net.post(server, token, "app-session").getString("cookie")
                runOnUiThread {
                    if (isDestroyed) return@runOnUiThread
                    val secure = if (server.startsWith("https")) "; Secure" else ""
                    CookieManager.getInstance().setCookie(server, "pring=$cookie; Path=/; HttpOnly; SameSite=Strict$secure") { b.web.loadUrl("$server/") }
                }
            } catch (e: HttpError) {
                if (e.code == 401) Engine.handler.post { Engine.upload() }
                runOnUiThread { if (!isDestroyed) failed(e.message!!) }
            } catch (_: IOException) { runOnUiThread { if (!isDestroyed) failed(getString(R.string.no_server)) } }
        }
    }

    companion object { const val ASK_HELP = "app.pring.ASK_HELP" }
}

/** Connects this phone with the code from the server, by link or by hand. */
class PairActivity : Screen() {
    private lateinit var b: ActivityPairBinding

    override fun onCreate(s: Bundle?) {
        super.onCreate(s)
        b = ActivityPairBinding.inflate(layoutInflater); show(b.root)
        b.connect.setOnClickListener { connect() }
        if (s == null) fill(intent)
    }
    override fun onNewIntent(i: Intent) { super.onNewIntent(i); fill(i) }

    private fun fill(i: Intent) {
        val u = i.data?.takeIf { it.scheme == "pring" && it.isHierarchical } ?: return
        b.server.setText(u.getQueryParameter("server")); b.code.setText(u.getQueryParameter("code"))
        b.replace.isVisible = Engine.store.paired
        if (Engine.store.paired) b.replace.text = getString(R.string.replaces, Engine.store.person, Engine.store.server)
    }

    private fun connect() {
        val server = Net.cleanServer(b.server.text.toString()); val code = b.code.text.toString().trim()
        if (server == null) return error(getString(R.string.bad_server))
        if (code.isEmpty()) return error(getString(R.string.need_code))
        b.connect.isEnabled = false; b.error.isVisible = false
        thread {
            val fail = try { val r = Net.pair(server, code); Engine.handler.post { Engine.paired(server, r); runOnUiThread { done() } }; null }
            catch (e: HttpError) { e.message } catch (_: IOException) { getString(R.string.no_server_at, server) } catch (_: org.json.JSONException) { getString(R.string.not_pring, server) }
            if (fail != null) runOnUiThread { b.connect.isEnabled = true; error(fail) }
        }
    }
    private fun done() {
        startActivity(Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP))
        startActivity(Intent(this, PhoneActivity::class.java)); finish()
    }
    private fun error(t: String) { b.error.text = t; b.error.isVisible = true }
}

/** Everything Android has to allow, with one button for each thing still missing. */
class PhoneActivity : Screen() {
    private lateinit var b: ActivityPhoneBinding
    private val locationAsk = registerForActivityResult(RequestMultiplePermissions()) { if (!Access.fineLocation(this)) openSettings(); draw() }
    private val backgroundAsk = registerForActivityResult(RequestPermission()) { if (!it) openSettings(); draw() }
    private val notifyAsk = registerForActivityResult(RequestPermission()) { if (!it) openSettings(); draw() }

    override fun onCreate(s: Bundle?) {
        super.onCreate(s)
        b = ActivityPhoneBinding.inflate(layoutInflater); show(b.root)
        b.back.setOnClickListener { finish() }
        b.disconnect.setOnClickListener {
            MaterialAlertDialogBuilder(this).setTitle(R.string.disconnect_title).setMessage(R.string.disconnect_message)
                .setPositiveButton(R.string.disconnect) { _, _ -> Engine.unpair() }.setNegativeButton(R.string.cancel, null).show()
        }
    }

    override fun onResume() { super.onResume(); if (Engine.store.paired && Access.fineLocation(this)) TrackerService.start(this, visible = true) }

    @SuppressLint("BatteryLife", "InlinedApi")
    override fun draw() {
        val s = Engine.store
        if (!s.paired) { finish(); return }
        b.who.text = getString(R.string.shares_as, s.person, s.server)
        b.state.text = TrackerService.statusText(this)
        val pkg = "package:$packageName".toUri()
        row(b.location, R.drawable.ic_pin, R.string.p_location, R.string.p_location_why, Access.fineLocation(this)) { locationAsk.launch(arrayOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION)) }
        row(b.always, R.drawable.ic_clock, R.string.p_always, R.string.p_always_why, Access.background(this), Access.fineLocation(this)) { backgroundAsk.launch(Manifest.permission.ACCESS_BACKGROUND_LOCATION) }
        row(b.notify, R.drawable.ic_bell, R.string.p_notify, R.string.p_notify_why, Access.notifications(this)) { if (Build.VERSION.SDK_INT >= 33) notifyAsk.launch(Manifest.permission.POST_NOTIFICATIONS) else openSettings() }
        row(b.battery, R.drawable.ic_battery, R.string.p_battery, R.string.p_battery_why, Access.battery(this)) { go(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, pkg)) }
        row(b.screen, R.drawable.ic_phone, R.string.p_screen, R.string.p_screen_why, Access.fullScreen(this)) { go(Intent(Settings.ACTION_MANAGE_APP_USE_FULL_SCREEN_INTENT, pkg)) }
        val done = listOf(Access.fineLocation(this), Access.background(this), Access.notifications(this), Access.battery(this), Access.fullScreen(this)).count { it }
        b.progress.text = if (done == 5) getString(R.string.all_allowed) else getString(R.string.progress, done)
        b.back.setText(if (Access.all(this)) R.string.open_map else R.string.later)
    }

    private fun row(r: RowAccessBinding, icon: Int, title: Int, why: Int, ok: Boolean, enabled: Boolean = true, fix: () -> Unit) {
        r.icon.setImageResource(if (ok) R.drawable.ic_check else icon); r.icon.setBackgroundResource(if (ok) R.drawable.bubble_ok else R.drawable.bubble)
        r.icon.setColorFilter(if (ok) android.graphics.Color.WHITE else getColor(R.color.on_blue))
        r.title.setText(title); r.why.setText(why); r.fix.isEnabled = enabled
        r.fix.visibility = if (ok) View.GONE else View.VISIBLE; r.ok.visibility = if (ok) View.VISIBLE else View.GONE
        r.fix.contentDescription = getString(R.string.allow_x, getString(title)); r.fix.setOnClickListener { fix() }
    }
    private fun go(i: Intent) { try { startActivity(i) } catch (_: ActivityNotFoundException) { openSettings() } }
    private fun openSettings() = startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, "package:$packageName".toUri()))
}

/** Shown to the person who called for help: says plainly whether it got through. */
class SosActivity : Screen() {
    private lateinit var b: ActivitySosBinding
    override fun onCreate(s: Bundle?) {
        super.onCreate(s)
        b = ActivitySosBinding.inflate(layoutInflater); show(b.root)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        b.safe.setOnClickListener {
            MaterialAlertDialogBuilder(this).setTitle(R.string.safe_title).setMessage(R.string.safe_message)
                .setPositiveButton(R.string.safe) { _, _ -> Engine.imSafe() }.setNegativeButton(R.string.cancel, null).show()
        }
        b.call.setOnClickListener { try { startActivity(Intent(Intent.ACTION_DIAL, Uri.fromParts("tel", number(), null))) } catch (_: ActivityNotFoundException) { b.call.isVisible = false } }
    }
    private fun number() = Engine.store.config.optString("emergency_number", "911")

    override fun draw() {
        val s = Engine.store
        if (s.sosId == null) { finish(); return }
        val people = ArrayList<JSONObject>().apply { Engine.mySos?.getJSONArray("people")?.each { add(it) } }
        val coming = people.filter { !it.isNull("responding") }.joinToString { it.getString("name") }
        val got = people.filter { !it.isNull("delivered") }
        b.title.setText(when { s.sosEnding -> R.string.sos_ending; s.sosSent -> R.string.sos_sent; else -> R.string.sos_sending })
        b.detail.text = when {
            s.sosEnding -> getString(R.string.sos_ending_text)
            !s.sosSent -> getString(R.string.sos_sending_text)
            people.isEmpty() -> getString(R.string.sos_nobody)
            coming.isNotEmpty() -> getString(R.string.sos_coming, coming)
            got.isEmpty() -> getString(R.string.sos_no_phones_yet)
            else -> getString(R.string.sos_reached, got.joinToString { it.getString("name") })
        }
        b.call.isVisible = number().isNotEmpty(); b.call.text = getString(R.string.call_number, number())
        b.safe.isEnabled = !s.sosEnding
    }
}

/** Full-screen alarm when someone else calls for help. */
class AlarmActivity : Screen() {
    private lateinit var b: ActivityAlarmBinding
    private var id = ""
    override fun onCreate(s: Bundle?) {
        super.onCreate(s)
        if (Build.VERSION.SDK_INT >= 27) { setShowWhenLocked(true); setTurnScreenOn(true) }
        else @Suppress("DEPRECATION") window.addFlags(WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED or WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        b = ActivityAlarmBinding.inflate(layoutInflater); show(b.root)
        id = intent.getStringExtra("id").orEmpty()
        b.going.setOnClickListener { Engine.silence(id, true) }
        b.mute.setOnClickListener { Engine.silence(id, false); b.mute.isVisible = false }
        b.map.setOnClickListener {
            val s = alert() ?: return@setOnClickListener
            Engine.silence(id, false)
            val at = "${s.getDouble("lat")},${s.getDouble("lon")}"
            if (!view("google.navigation:q=$at".toUri())) view("https://www.google.com/maps/dir/?api=1&destination=$at".toUri())
        }
        b.open.setOnClickListener { Engine.silence(id, false); startActivity(Intent(this, MainActivity::class.java)) }
    }
    override fun onNewIntent(i: Intent) { super.onNewIntent(i); id = i.getStringExtra("id").orEmpty(); b.mute.isVisible = true; draw() }
    private fun alert() = Engine.alerts.firstOrNull { it.getString("id") == id }

    override fun draw() {
        val s = alert() ?: run { finish(); return }
        b.title.text = getString(R.string.needs_help, s.getString("name"))
        var mine = false; val names = ArrayList<String>()
        s.getJSONArray("people").each { if (!it.isNull("responding")) { if (it.getInt("user_id") == Engine.store.personId) mine = true else names += it.getString("name") } }
        b.detail.text = listOfNotNull(if (mine) getString(R.string.you_responding, s.getString("name")) else null,
            if (names.isNotEmpty()) getString(R.string.others_responding, names.joinToString()) else null).joinToString("\n").ifEmpty { getString(R.string.nobody_responding) }
        b.going.isVisible = !mine; b.map.isVisible = !s.isNull("lat")
    }
}
