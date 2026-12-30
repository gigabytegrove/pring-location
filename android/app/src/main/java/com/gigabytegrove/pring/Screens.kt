package com.gigabytegrove.pring

import android.Manifest
import android.annotation.SuppressLint
import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.view.View
import android.view.WindowManager
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.activity.OnBackPressedCallback
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts.PickVisualMedia
import androidx.activity.result.contract.ActivityResultContracts.RequestMultiplePermissions
import androidx.activity.result.contract.ActivityResultContracts.StartActivityForResult
import androidx.appcompat.app.AppCompatActivity
import androidx.core.net.toUri
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.isVisible
import androidx.core.view.updatePadding
import androidx.webkit.JavaScriptReplyProxy
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import com.gigabytegrove.pring.databinding.*
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONException
import org.json.JSONObject
import java.io.ByteArrayInputStream
import java.io.IOException
import java.io.InputStream
import java.util.concurrent.Executors
import kotlin.concurrent.thread

abstract class Screen : AppCompatActivity() {
    protected fun navigationSettings() { try { startActivity(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS)) } catch (_: ActivityNotFoundException) { } }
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
    override fun onStart() { super.onStart(); Engine.visible++; Engine.watch(watcher); draw() }
    override fun onStop() { super.onStop(); Engine.visible--; Engine.unwatch(watcher) }
    protected fun view(uri: Uri) = try { startActivity(Intent(Intent.ACTION_VIEW, uri)); true } catch (_: ActivityNotFoundException) { false }
}

/** The map. The interface is part of the app; only the data comes from the server, and the phone keeps a copy of that. */
class MainActivity : Screen() {
    private lateinit var b: ActivityMainBinding
    private val io = Executors.newFixedThreadPool(4)
    private val main = Handler(Looper.getMainLooper())
    private var page: JavaScriptReplyProxy? = null
    private var picking: ValueCallback<Array<Uri>>? = null
    private val pick = registerForActivityResult(PickVisualMedia()) { u -> picking?.onReceiveValue(if (u == null) null else arrayOf(u)); picking = null }
    /** Android's own list of ringtones and alarms. What it answers with goes back to the page that asked. */
    private var toned: ((Uri?) -> Unit)? = null
    private val pickTone = registerForActivityResult(StartActivityForResult()) { r ->
        @Suppress("DEPRECATION") toned?.invoke(r.data?.getParcelableExtra(android.media.RingtoneManager.EXTRA_RINGTONE_PICKED_URI)); toned = null
    }

    override fun onCreate(s: Bundle?) {
        super.onCreate(s)
        if (!Engine.store.paired) { startActivity(Intent(this, PairActivity::class.java)); finish(); return }
        b = ActivityMainBinding.inflate(layoutInflater); show(b.root)
        b.help.setOnClickListener { help() }
        b.status.setOnClickListener { startActivity(Intent(this, PhoneActivity::class.java)) }
        setUpWeb()
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() { if (page == null) moveTaskToBack(true) else tell(JSONObject().put("back", true)) }
        })
        handle(intent)
    }

    override fun onNewIntent(i: Intent) { super.onNewIntent(i); handle(i) }

    /** Where a notification or the widget wants to go, kept until the page is there to do it. */
    private var opening: Any? = null
    private fun go() { if (page != null && opening != null) { tell(JSONObject().put("open", opening)); opening = null } }

    private fun handle(i: Intent) {
        i.getStringExtra("ping")?.let { Notify.pingDone(it); Engine.answerPing(it); i.removeExtra("ping") }
        i.getStringExtra("open")?.let { opening = it; i.removeExtra("open") }
        if (i.hasExtra("message_sender")) { opening = org.json.JSONArray().put("messages").put(i.getIntExtra("message_sender", 0)); i.removeExtra("message_sender") }
        if (i.hasExtra("person")) { opening = org.json.JSONArray().put("person").put(i.getIntExtra("person", 0)); i.removeExtra("person") }
        if (i.hasExtra("suggest")) { val g = i.getLongExtra("suggest", 0); Notify.suggestDone(g); opening = org.json.JSONArray().put("suggest").put(g); i.removeExtra("suggest") }
        go()
        if (i.action == ASK_HELP) { i.action = null; help() }
    }

    override fun onStart() {
        super.onStart()
        if (!Engine.store.paired || !::b.isInitialized) return
        TrackerService.start(this, visible = true); swap()
        if (page != null) watch()
    }
    override fun onStop() {
        super.onStop()
        Engine.activeConversation = null
        main.removeCallbacksAndMessages(RETRY); socket?.cancel(); socket = null; Engine.bridge.online = false; Tones.stopPreview()
        if (::b.isInitialized) io.execute { Engine.mirror.flush() }
        swap()
    }
    private var conversationForeground = false
    override fun onPause() { conversationForeground = false; Engine.activeConversation = null; super.onPause() }
    override fun onResume() { super.onResume(); conversationForeground = true; tell(JSONObject().put("conversationSync", true)) }
    override fun onDestroy() { Engine.activeConversation = null; io.shutdown(); if (::b.isInitialized) b.web.destroy(); super.onDestroy() }

    override fun draw() {
        if (!::b.isInitialized) return
        if (!Engine.store.paired) { startActivity(Intent(this, PairActivity::class.java)); finish(); return }
        val blocked = !Access.all(this)
        b.status.text = if (blocked) getString(R.string.finish_setup) else TrackerService.statusText(this)
        b.status.setTextColor(getColor(if (blocked || Engine.lastError != null) R.color.sos_text else R.color.ink))
        val active = Engine.store.sosId != null
        b.help.setText(if (active) R.string.help_active_short else R.string.sos)
        b.help.contentDescription = getString(if (active) R.string.help_active_short else R.string.call_for_help)
        if (Ui.hurry && shown >= 0 && shown != Ui.code) { Ui.hurry = false; load() }
        tell(JSONObject().put("status", status()))
        if (!Engine.bridge.online) Engine.bridge.me(Engine.lastFix)?.let { tell(JSONObject().put("local", it)) }
    }

    /** One small button, one confirmation, and the confirmation has to be held so it can't happen in a pocket. */
    private fun help() {
        if (Engine.store.sosId != null) { startActivity(Intent(this, SosActivity::class.java)); return }
        val v = DialogHelpBinding.inflate(layoutInflater)
        val d = MaterialAlertDialogBuilder(this).setTitle(R.string.help_title).setMessage(R.string.help_message).setView(v.root).setNegativeButton(R.string.cancel, null).show()
        v.hold.onHeld = { d.dismiss(); Engine.callForHelp(); startActivity(Intent(this, SosActivity::class.java)) }
    }

    // ---- what the settings pages ask the phone itself to do

    private fun status() = JSONObject().put("server", Engine.store.server).put("version", Ui.name).put("text", TrackerService.statusText(this))
        .put("problem", Engine.lastError != null).put("missing", Access.missing(this)).put("update", Updater.waiting != null).put("updating", Updater.report())
        .put("nav", Engine.store.nav && Navigation.allowed(this)).put("widgets", android.appwidget.AppWidgetManager.getInstance(this).isRequestPinAppWidgetSupported)
        .put("tones", true).put("layers", true).put("crash", Engine.store.crash).put("hide", Engine.store.hideNote).put("hide_ok", Access.quiet(this)).put("motion", Motion.possible(this))
        .put("contacts", org.json.JSONArray(Texting.contacts().map { it.getString("name") }))

    private fun app(q: JSONObject) {
        val id = q.getInt("id"); val body = q.optJSONObject("body") ?: JSONObject(); val on = body.optBoolean("on")
        fun answer(data: JSONObject = JSONObject()) = tell(JSONObject().put("id", id).put("data", data))
        fun fail(why: String) = tell(JSONObject().put("id", id).put("error", why))
        fun slowly(work: () -> JSONObject) { if (!io.isShutdown) io.execute {
            val r = try { JSONObject().put("id", id).put("data", work()) } catch (e: IOException) { JSONObject().put("id", id).put("error", if (e is HttpError) e.message else getString(R.string.no_server_now)) }
            main.post { tell(r) }
        } }
        when (q.getString("path").removePrefix("app/")) {
            "conversation" -> { Engine.activeConversation = if (conversationForeground) body.optString("target").takeIf { it == "all" || it.toIntOrNull()?.let { n -> n > 0 } == true } else null; answer() }
            "status" -> slowly { status().put("maps", Engine.tiles.size()) }
            "server" -> slowly {
                val to = Net.cleanServer(body.optString("url")) ?: throw HttpError(0, getString(R.string.bad_server))
                Net.problem(this, to, Engine.store.token, Engine.store.personId)?.let { throw HttpError(0, it) }
                Engine.changeServer(to); JSONObject().put("server", to)
            }
            "unlock" -> slowly { val r = Net.post(Engine.store.server!!, Engine.store.token, "unlock", JSONObject().put("password", body.optString("password"))); Engine.bridge.admin = r.getString("token"); JSONObject() }
            "clear-maps" -> slowly { Engine.tiles.clear(); JSONObject() }
            "permissions" -> { startActivity(Intent(this, PhoneActivity::class.java)); answer() }
            "sounds" -> { try { startActivity(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, packageName)) } catch (_: ActivityNotFoundException) { }; answer() }
            "tones" -> slowly { Tones.list(this) }
            "tone-play" -> { Tones.preview(this, body.optString("tone")); answer() }
            "tone-stop" -> { Tones.stopPreview(); answer() }
            "tone-set" -> { val k = Tones.kind(body.optString("kind")); slowly { if (k == null) throw HttpError(0, getString(R.string.t_bad)); try { Tones.set(this, k, body.optString("tone")) } catch (_: IllegalArgumentException) { throw HttpError(0, getString(R.string.t_bad)) }; Tones.list(this) } }
            "tone-pick" -> {
                val k = Tones.kind(body.optString("kind")); if (k == null) { fail(getString(R.string.t_bad)); return }
                Tones.stopPreview(); val now = Tones.current(this, k)
                toned = { u -> slowly {
                    if (u != null) { if (k.channel == null && !Tones.playable(this, u.toString())) throw HttpError(0, getString(R.string.t_locked)); Tones.set(this, k, u.toString()) }
                    Tones.list(this)
                } }
                try { pickTone.launch(Intent(android.media.RingtoneManager.ACTION_RINGTONE_PICKER).putExtra(android.media.RingtoneManager.EXTRA_RINGTONE_TYPE, android.media.RingtoneManager.TYPE_ALL)
                    .putExtra(android.media.RingtoneManager.EXTRA_RINGTONE_TITLE, getString(k.title)).putExtra(android.media.RingtoneManager.EXTRA_RINGTONE_SHOW_SILENT, false)
                    .putExtra(android.media.RingtoneManager.EXTRA_RINGTONE_SHOW_DEFAULT, false).putExtra(android.media.RingtoneManager.EXTRA_RINGTONE_EXISTING_URI, now.takeIf { it.startsWith("content://") }?.toUri())) }
                catch (_: ActivityNotFoundException) { toned = null; fail(getString(R.string.t_no_picker)) }
            }
            "crash" -> { Engine.store.crash = on; answer() }
            "navigation" -> { Engine.store.nav = on; val ask = on && !Navigation.allowed(this); if (ask) navigationSettings(); answer(JSONObject().put("settings", ask)) }
            "hide" -> { Engine.store.hideNote = on; val ask = on != Access.quiet(this); if (ask) try { startActivity(Notify.trackingSettings(this)) } catch (_: ActivityNotFoundException) { }; answer(JSONObject().put("settings", ask)) }
            "widget" -> { android.appwidget.AppWidgetManager.getInstance(this).requestPinAppWidget(android.content.ComponentName(this, Widget::class.java), null, null); answer() }
            "face" -> slowly { Engine.mirror.setFace(body.getInt("person"), android.util.Base64.decode(body.getString("png"), android.util.Base64.DEFAULT)); JSONObject() }
            "help" -> { help(); answer() }
            "update" -> {
                val may = !Updater.needsLeave
                if (may) Engine.handler.post { Updater.insist() } else startActivity(Intent(this, PhoneActivity::class.java))
                answer(JSONObject().put("allowed", may))
            }
            "background" -> { moveTaskToBack(true); answer() }
            "disconnect" -> { answer(); Engine.unpair() }
            else -> fail("This app version doesn't know that setting")
        }
    }

    // ---- the interface

    @SuppressLint("SetJavaScriptEnabled", "RequiresFeature") // runs only the pages packed into this app; the feature is checked first
    private fun setUpWeb() {
        if (!WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) { b.web.isVisible = false; b.old.isVisible = true; return }
        b.web.settings.apply { javaScriptEnabled = true; domStorageEnabled = true /* remembers the kind of map */; allowFileAccess = false; allowContentAccess = false }
        b.web.setBackgroundColor(getColor(R.color.ground))
        WebViewCompat.addWebMessageListener(b.web, "pringNative", setOf(HOME)) { _, m, _, isMain, reply ->
            if (!isMain) return@addWebMessageListener
            page = reply
            val q = JSONObject(m.data ?: return@addWebMessageListener)
            b.bar.isVisible = false // the page has its own header, with the same button
            if (q.optBoolean("watch")) { Ui.works(); watch(); go() }
            else if (q.optString("path").startsWith("app/")) app(q)
            else if (!io.isShutdown) io.execute {
                val a = Engine.bridge.handle(q)
                if (q.optString("path") == "messages/seen" && !a.has("error") && q.optJSONObject("body")?.optBoolean("read") == true) q.optJSONObject("body")?.optJSONArray("ids")?.let { Notify.messagesRead(it) }
                main.post { tell(a) } }
        }
        b.web.webViewClient = object : WebViewClient() {
            override fun onRenderProcessGone(v: WebView, d: android.webkit.RenderProcessGoneDetail): Boolean { page = null; recreate(); return true }
            override fun shouldInterceptRequest(v: WebView, r: WebResourceRequest) = serve(r.url)
            override fun shouldOverrideUrlLoading(v: WebView, r: WebResourceRequest): Boolean {
                if (r.url.toString().startsWith("$HOME/")) return false
                if (r.url.scheme == "https") view(r.url)
                return true
            }
        }
        b.web.webChromeClient = object : WebChromeClient() {
            override fun onShowFileChooser(v: WebView, cb: ValueCallback<Array<Uri>>, p: FileChooserParams): Boolean {
                picking?.onReceiveValue(null); picking = cb
                pick.launch(PickVisualMediaRequest(PickVisualMedia.ImageOnly)); return true
            }
        }
        load()
    }

    /** Which screens are on display. New ones are swapped in while nobody is looking, or at once if someone asked for the update. */
    private var shown = -1
    private fun load() {
        shown = Ui.code; page = null; b.web.clearCache(true); b.web.loadUrl("$HOME/")
        if (!Ui.proven) main.postDelayed({ if (shown == Ui.code && !Ui.proven && Engine.visible > 0 && !isDestroyed) { Ui.discard(); load() } }, 20_000)
    }
    private fun swap() { if (::b.isInitialized && shown >= 0 && shown != Ui.code) load() }

    /** Everything the page asks for is answered here; the page itself never touches the network. */
    private fun serve(u: Uri): WebResourceResponse {
        val path = u.path.orEmpty()
        if (u.toString().startsWith("$HOME/")) try {
            if (path == "/") {
                val html = Ui.open(this, "index.html").use { it.readBytes().decodeToString() }.replace("{{name}}", getString(R.string.app_name))
                return WebResourceResponse("text/html", "utf-8", 200, "OK", mapOf("Content-Security-Policy" to
                    "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; form-action 'none'"), html.byteInputStream())
            }
            if (path.startsWith("/static/")) return WebResourceResponse(TYPES[path.substringAfterLast('.')] ?: "application/octet-stream", null, Ui.open(this, path.removePrefix("/static/")))
            TILE.matchEntire(path)?.destructured?.let { (layer, z, x, y) ->
                return WebResourceResponse(if (layer.isEmpty()) "image/png" else "image/jpeg", null, Later { Engine.bridge.tile(Engine.tiles, z.toInt(), x.toInt(), y.toInt(), layer) ?: ByteArray(0) })
            }
            if (PHOTO.matches(path)) return WebResourceResponse("image/jpeg", null, Later { Engine.bridge.photo(path.removePrefix("/api/")) ?: ByteArray(0) })
        } catch (e: IOException) { android.util.Log.w("Pring", "Missing $path", e) }
        return WebResourceResponse("text/plain", "utf-8", 404, "Not found", emptyMap(), ByteArrayInputStream(ByteArray(0)))
    }

    /** Does its work when first read, so slow squares don't hold each other up. */
    private class Later(private val get: () -> ByteArray) : InputStream() {
        private val s by lazy { ByteArrayInputStream(get()) }
        override fun read() = s.read()
        override fun read(b: ByteArray, off: Int, len: Int) = s.read(b, off, len)
        override fun available() = s.available()
    }

    private fun tell(m: JSONObject) { try { page?.postMessage(m.toString()) } catch (_: IllegalStateException) { page = null } }

    // ---- live positions while the map is open

    private var socket: WebSocket? = null
    private var backoff = 1000L
    private fun watch() {
        val server = Engine.store.server ?: return; val token = Engine.store.token ?: return
        main.removeCallbacksAndMessages(RETRY); socket?.cancel()
        socket = Net.socket(server, token, object : WebSocketListener() {
            override fun onMessage(webSocket: WebSocket, text: String) {
                val m = try { JSONObject(text) } catch (_: JSONException) { return }
                if (m.optString("type") == "state") Engine.mirror.setState(JSONObject(text)) else Engine.mirror.apply(JSONObject(text))
                main.post { if (webSocket === socket) { backoff = 1000; Engine.bridge.online = true; tell(JSONObject().put("live", m)) } }
            }
            override fun onClosing(webSocket: WebSocket, code: Int, reason: String) { webSocket.close(1000, null); lost(webSocket) }
            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) = lost(webSocket)
        }, view = true)
    }
    private fun lost(ws: WebSocket) { main.post {
        if (ws !== socket) return@post
        socket = null; Engine.bridge.online = false
        tell(JSONObject().put("online", false)); draw()
        main.postAtTime(::watch, RETRY, android.os.SystemClock.uptimeMillis() + backoff); backoff = minOf(backoff * 2, 10_000)
    } }

    companion object {
        const val ASK_HELP = "com.gigabytegrove.pring.ASK_HELP"
        private const val HOME = "https://appassets.androidplatform.net" // reserved by Google for pages inside apps; never on the internet
        private val RETRY = Any()
        private val TILE = Regex("/tiles/(photo/|hybrid/|)(\\d{1,2})/(\\d{1,7})/(\\d{1,7})\\.png")
        private val PHOTO = Regex("/api/people/\\d+/photo/\\w+")
        private val TYPES = mapOf("js" to "text/javascript", "css" to "text/css", "svg" to "image/svg+xml", "png" to "image/png", "woff2" to "font/woff2")
    }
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
        startActivity(Intent(this, PhoneActivity::class.java).putExtra("go", true)); finish()
    }
    private fun error(t: String) { b.error.text = t; b.error.isVisible = true }
}

/** Gets this phone ready with one button: Android's own questions come one after another. Then shows how it is set up. */
class PhoneActivity : Screen() {
    private lateinit var b: ActivityPhoneBinding
    private val main = Handler(Looper.getMainLooper())
    private var asked: Access.Step? = null
    /** Android stops asking after a "no", so the next press has to lead to its settings instead. */
    private var refused = false
    private var straightOn = false
    private val ask = registerForActivityResult(RequestMultiplePermissions()) { answered() }
    private val visit = registerForActivityResult(StartActivityForResult()) { main.postDelayed(::answered, 300) } // some phones save the answer a moment late

    private fun answered() {
        if (isDestroyed) return
        val s = asked ?: return draw(); asked = null
        if (Access.done(this, s)) { refused = false; next() } else { refused = true; draw() }
    }

    @SuppressLint("BatteryLife", "InlinedApi")
    private fun next() {
        val s = Access.next(this)
        if (s == null) { draw(); if (straightOn) finish(); return }
        asked = s; val pkg = "package:$packageName".toUri()
        when {
            refused && s in listOf(Access.Step.LOCATION, Access.Step.NOTIFY, Access.Step.ALWAYS) -> { hint(s); open(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, pkg)) }
            s == Access.Step.LOCATION -> ask.launch(listOfNotNull(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION, if (Build.VERSION.SDK_INT >= 33) Manifest.permission.POST_NOTIFICATIONS else null).toTypedArray())
            s == Access.Step.NOTIFY -> if (Build.VERSION.SDK_INT >= 33) ask.launch(arrayOf(Manifest.permission.POST_NOTIFICATIONS)) else open(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, packageName))
            s == Access.Step.ALWAYS -> { hint(s); ask.launch(arrayOf(Manifest.permission.ACCESS_BACKGROUND_LOCATION)) }
            s == Access.Step.BATTERY -> open(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, pkg))
            s == Access.Step.UPDATE -> { hint(s); open(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, pkg)) }
            else -> open(Intent(Settings.ACTION_MANAGE_APP_USE_FULL_SCREEN_INTENT, pkg))
        }
    }
    private fun hint(s: Access.Step) = android.widget.Toast.makeText(this, when (s) { Access.Step.NOTIFY -> R.string.hint_notify; Access.Step.UPDATE -> R.string.hint_update; else -> R.string.hint_always }, android.widget.Toast.LENGTH_LONG).show()
    private fun open(i: Intent) { try { visit.launch(i) } catch (_: ActivityNotFoundException) { visit.launch(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, "package:$packageName".toUri())) } }

    override fun onCreate(s: Bundle?) {
        super.onCreate(s)
        b = ActivityPhoneBinding.inflate(layoutInflater); show(b.root)
        b.back.setOnClickListener { finish() }
        b.allow.setOnClickListener { next() }
        if (s == null && intent.getBooleanExtra("go", false)) { straightOn = true; b.root.post { next() } }
        b.address.setOnClickListener { changeAddress() }
        b.disconnect.setOnClickListener {
            MaterialAlertDialogBuilder(this).setTitle(R.string.disconnect_title).setMessage(R.string.disconnect_message)
                .setPositiveButton(R.string.disconnect) { _, _ -> Engine.unpair() }.setNegativeButton(R.string.cancel, null).show()
        }
    }

    private fun changeAddress() {
        val v = DialogAddressBinding.inflate(layoutInflater); v.server.setText(Engine.store.server)
        val d = MaterialAlertDialogBuilder(this).setTitle(R.string.change_address).setMessage(R.string.change_address_text).setView(v.root)
            .setPositiveButton(R.string.save, null).setNegativeButton(R.string.cancel, null).show()
        val save = d.getButton(android.content.DialogInterface.BUTTON_POSITIVE)
        save.setOnClickListener { // stays open until the address is proven to work
            val to = Net.cleanServer(v.server.text.toString())
            if (to == null) { v.box.error = getString(R.string.bad_server); return@setOnClickListener }
            save.isEnabled = false; v.box.error = null
            thread {
                val wrong = Net.problem(this, to, Engine.store.token, Engine.store.personId)
                if (wrong == null) Engine.changeServer(to)
                runOnUiThread { if (!isDestroyed) { save.isEnabled = true; if (wrong == null) d.dismiss() else v.box.error = wrong } }
            }
        }
    }

    override fun onResume() { super.onResume(); if (Engine.store.paired && Access.fineLocation(this)) TrackerService.start(this, visible = true) }

    override fun draw() {
        val s = Engine.store
        if (!s.paired) { finish(); return }
        val left = Access.missing(this)
        b.who.text = getString(R.string.shares_as, s.person, s.server)
        b.state.text = TrackerService.statusText(this)
        b.heading.setText(if (left > 0) R.string.setup_title else R.string.this_phone)
        b.progress.text = if (left == 0) getString(R.string.all_allowed) else if (refused) getString(R.string.setup_refused) else getString(R.string.setup_text)
        b.allow.isVisible = left > 0; b.allow.setText(if (left == Access.Step.entries.size) R.string.setup_go else R.string.setup_continue)
        step(b.location, R.drawable.ic_pin, R.string.p_location, R.string.p_location_why, Access.fineLocation(this))
        step(b.notify, R.drawable.ic_bell, R.string.p_notify, R.string.p_notify_why, Access.notifications(this))
        step(b.always, R.drawable.ic_clock, R.string.p_always, R.string.p_always_why, Access.background(this))
        step(b.battery, R.drawable.ic_battery, R.string.p_battery, R.string.p_battery_why, Access.battery(this))
        step(b.screen, R.drawable.ic_phone, R.string.p_screen, R.string.p_screen_why, Access.fullScreen(this))
        step(b.update, R.drawable.ic_update, R.string.p_update, R.string.p_update_why, Access.install(this))
        // Nothing below matters for a first start.
        b.more.isVisible = left == 0
        step(b.hide, R.drawable.ic_bell, R.string.p_hide, R.string.p_hide_why, Access.quiet(this)) { open(Notify.trackingSettings(this)) }
        b.hide.fix.setText(R.string.hide); b.hide.ok.setText(R.string.hidden)
        b.version.text = getString(if (Updater.waiting != null) R.string.version_waiting else R.string.version, Ui.name)
        b.back.setText(if (left == 0) R.string.open_map else R.string.later)
    }

    private fun step(r: RowAccessBinding, icon: Int, title: Int, why: Int, ok: Boolean, fix: (() -> Unit)? = null) {
        r.icon.setImageResource(if (ok) R.drawable.ic_check else icon); r.icon.setBackgroundResource(if (ok) R.drawable.bubble_ok else R.drawable.bubble)
        r.icon.setColorFilter(if (ok) android.graphics.Color.WHITE else getColor(R.color.on_blue))
        r.title.setText(title); r.why.setText(why); r.fix.isVisible = !ok && fix != null; r.ok.isVisible = ok && fix != null
        r.fix.contentDescription = getString(R.string.allow_x, getString(title)); r.fix.setOnClickListener { fix?.invoke() }
    }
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
        b.text.setOnClickListener { try { startActivity(Texting.compose()) } catch (_: ActivityNotFoundException) { b.text.isVisible = false } }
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
        b.text.isVisible = Texting.contacts().isNotEmpty() && !s.sosEnding
        b.call.isVisible = number().isNotEmpty(); b.call.text = getString(R.string.call_number, number())
        b.safe.isEnabled = !s.sosEnding
    }
}

/** "Are you OK?" after a suspected crash. */
class CrashActivity : Screen() {
    private lateinit var b: ActivityCrashBinding
    private val main = Handler(Looper.getMainLooper())
    private val tick = object : Runnable { override fun run() { draw(); main.postDelayed(this, 250) } }
    override fun onCreate(s: Bundle?) {
        super.onCreate(s)
        if (Build.VERSION.SDK_INT >= 27) { setShowWhenLocked(true); setTurnScreenOn(true) }
        else @Suppress("DEPRECATION") window.addFlags(WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED or WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        b = ActivityCrashBinding.inflate(layoutInflater); show(b.root)
        b.fine.setOnClickListener { Crash.fine(); finish() }
        b.now.setOnClickListener { Crash.call() }
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) { override fun handleOnBackPressed() = Unit }) // a stray swipe must not count as an answer
    }
    override fun onResume() { super.onResume(); main.post(tick) }
    override fun onPause() { super.onPause(); main.removeCallbacks(tick) }
    override fun draw() {
        if (Crash.until == 0L) { if (Engine.store.sosId != null) startActivity(Intent(this, SosActivity::class.java)); finish(); return }
        val left = ((Crash.until - android.os.SystemClock.elapsedRealtime() + 999) / 1000).coerceAtLeast(0).toInt()
        b.detail.text = resources.getQuantityString(R.plurals.crash_text, left, left)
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
        b.title.text = getString(if (s.optString("reason") == "crash") R.string.may_have_crashed else R.string.needs_help, s.getString("name"))
        var mine = false; val names = ArrayList<String>()
        s.getJSONArray("people").each { if (!it.isNull("responding")) { if (it.getInt("user_id") == Engine.store.personId) mine = true else names += it.getString("name") } }
        b.detail.text = listOfNotNull(if (mine) getString(R.string.you_responding, s.getString("name")) else null,
            if (names.isNotEmpty()) getString(R.string.others_responding, names.joinToString()) else null).joinToString("\n").ifEmpty { getString(R.string.nobody_responding) }
        b.going.isVisible = !mine; b.map.isVisible = !s.isNull("lat")
    }
}
