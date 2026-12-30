package com.gigabytegrove.pring

import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.location.Location
import android.location.LocationManager
import android.os.BatteryManager
import android.os.Handler
import android.os.HandlerThread
import android.os.Looper
import android.os.SystemClock
import android.util.Log
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.util.UUID
import java.util.concurrent.CopyOnWriteArraySet

/**
 * The app's core: uploads, commands from the server, and calls for help.
 * All work runs on one background thread, so nothing here needs locks. UI reads the @Volatile fields.
 */
@SuppressLint("StaticFieldLeak") // holds the application context only
object Engine {
    private const val TAG = "Pring"
    lateinit var ctx: Context private set
    lateinit var store: Store private set
    lateinit var queue: Queue private set
    lateinit var handler: Handler private set
    lateinit var mirror: Mirror private set
    lateinit var tiles: Tiles private set
    lateinit var bridge: Bridge private set
    private val main = Handler(Looper.getMainLooper())
    private val watchers = CopyOnWriteArraySet<() -> Unit>()

    @Volatile var lastUpload = 0L; private set          // elapsedRealtime
    @Volatile var lastError: String? = null; private set
    @Volatile var lastFix: Location? = null; private set
    @Volatile var alerts: List<JSONObject> = emptyList(); private set   // other people's active calls for help
    @Volatile var mySos: JSONObject? = null; private set                 // my own, as the server sees it
    private val shownPings = LinkedHashSet<String>()

    /** Set by the service while it runs. */
    @Volatile var onConfig: (() -> Unit)? = null
    @Volatile var fixNow: (() -> Unit)? = null
    @Volatile var uploaded: (() -> Unit)? = null
    /** How the phone is saving power right now, for the server. Set by the service. */
    @Volatile var power = ""
    /** How many of this app's screens are showing. */
    @Volatile var visible = 0
    @Volatile var activeConversation: String? = null

    fun init(c: Context) {
        ctx = c.applicationContext
        store = Store(ctx); Ui.init(ctx); queue = Queue(ctx)
        mirror = Mirror(ctx); tiles = Tiles(ctx); bridge = Bridge(store, mirror, queue)
        handler = Handler(HandlerThread("pring").apply { start() }.looper)
    }

    fun watch(f: () -> Unit) { watchers += f }
    fun unwatch(f: () -> Unit) { watchers -= f }
    private fun changed() = watchers.forEach { main.post(it) }
    fun refreshScreens() = changed()

    // ------------------------------------------------------------ locations

    fun onFix(l: Location) = handler.post {
        if (!store.paired || !l.latitude.isFinite() || !l.longitude.isFinite()) return@post
        lastFix = l
        queue.add(l.time, JSONObject().put("ts", l.time).put("lat", l.latitude).put("lon", l.longitude).apply {
            if (l.hasAccuracy()) put("acc", l.accuracy.toDouble())
            if (l.hasAltitude() && l.altitude in -2000.0..100000.0) put("alt", l.altitude)
            if (l.hasSpeed() && l.speed in 0f..1500f) put("speed", l.speed.toDouble())
            if (l.hasBearing() && l.bearing in 0f..360f) put("bearing", l.bearing.toDouble())
            battery().first?.let { put("battery", it) }
        })
        uploadIfDue()
    }

    private fun battery(): Pair<Int?, Boolean> {
        val i = ctx.registerReceiver(null, IntentFilter(Intent.ACTION_BATTERY_CHANGED)) ?: return null to false
        val level = i.getIntExtra(BatteryManager.EXTRA_LEVEL, -1); val scale = i.getIntExtra(BatteryManager.EXTRA_SCALE, -1)
        return (if (level >= 0 && scale > 0) level * 100 / scale else null) to (i.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) != 0)
    }

    private fun gpsState(): String = when {
        !Access.fineLocation(ctx) || !Access.background(ctx) -> "no_permission"
        !androidx.core.location.LocationManagerCompat.isLocationEnabled(ctx.getSystemService(LocationManager::class.java)) -> "off"
        lastFix.let { it == null || SystemClock.elapsedRealtimeNanos() - it.elapsedRealtimeNanos > 120_000_000_000 } -> "searching"
        else -> "ok"
    }

    private var fails = 0; private var notBefore = 0L
    /** While the server can't be reached: every report at first, then less and less often. Positions wait on the phone meanwhile. */
    private fun uploadIfDue() { if (store.sosId != null || SystemClock.elapsedRealtime() >= notBefore) upload() else changed() }
    private fun later() {
        val most = if (power == "still" || power == "asleep") 5 * 60_000L else 60_000L
        notBefore = SystemClock.elapsedRealtime() + if (fails == 0) 0 else minOf(15_000L shl minOf(fails - 1, 6), most); fails++
    }

    /** Sends everything waiting, or just a sign of life. Runs on the engine thread. */
    fun upload() {
        val server = store.server ?: return; val token = store.token ?: return
        try {
            do {
                val (points, last) = queue.batch()
                val (level, charging) = battery()
                val (drives, lastDrive) = queue.drive()
                val body = JSONObject().put("points", points).put("drive", drives).put("charging", charging).put("gps", gpsState())
                    .put("app_version", Net.VERSION).put("package", BuildConfig.APPLICATION_ID).put("update", Updater.report()).put("power", power).put("nav", Navigation.report() ?: JSONObject.NULL).apply { level?.let { put("battery", it) } }
                val reply = try { Live.points(body) ?: Net.post(server, token, "points", body) } catch (e: HttpError) {
                    if (e.code != 422) throw e
                    Log.e(TAG, "Server refused a batch of ${points.length()} locations; skipping it", e)
                    queue.removeThrough(last); queue.removeDrive(lastDrive); continue
                }
                if (points.length() > 0) queue.removeThrough(last)
                if (drives.length() > 0) queue.removeDrive(lastDrive)
                lastUpload = SystemClock.elapsedRealtime(); lastError = null; fails = 0; notBefore = 0
                sync(reply)
            } while (queue.size() > 0)
            uploaded?.invoke(); keepCopy() // everything that needs the radio, while it is on
        } catch (e: HttpError) {
            if (e.code == 401) disconnected() else { lastError = e.message; later() }
        } catch (e: IOException) {
            lastError = "Can't reach the server"; later(); move()
        } catch (e: org.json.JSONException) {
            Log.e(TAG, "Unreadable reply from the server", e); lastError = "The server sent a reply this app can't read. Update the app."
        }
        changed()
    }

    fun driveEvent(kind: String, value: Double) = handler.post {
        if (store.paired) queue.addDrive(JSONObject().put("ts", System.currentTimeMillis()).put("kind", kind).put("value", value))
    }

    private var refreshed = -REFRESH; private var days = -HOUR
    private const val REFRESH = 5 * 60_000L; private const val UNSEEN = 30 * 60_000L; private const val HOUR = 60 * 60_000L
    fun keepCopy() {
        val now = SystemClock.elapsedRealtime()
        val seen = ctx.getSystemService(android.os.PowerManager::class.java).isInteractive
        if (!store.paired || lastError != null || now - refreshed < (if (!seen) UNSEEN else if (Widget.used(ctx)) 60_000L else REFRESH)) return
        refreshed = now; Awake.during(15_000)
        val all = now - days >= HOUR; if (all) days = now
        // On its own thread: a slow download must never hold up a call for help.
        kotlin.concurrent.thread(name = "pring-copy") { try { bridge.refresh(ctx, all); if (all) tiles.trim() } catch (e: Exception) { Log.w(TAG, "Offline copy not refreshed", e) } }
    }

    /** Called every interval, so the server hears from us even when GPS has nothing new. */
    fun heartbeat(interval: Long, now: Boolean = false) = handler.post {
        if (store.paired) Updater.consider()
        pushSos()
        if (now || SystemClock.elapsedRealtime() - lastUpload > interval * 3 / 2) uploadIfDue()
    }

    // ------------------------------------------------------------ commands from the server

    fun onMessage(text: String) = handler.post {
        try {
            val m = JSONObject(text)
            when (m.getString("type")) {
                "sync" -> sync(m)
                "ping" -> pinged(m.getJSONObject("ping"))
                "ping_stop" -> Ring.cancel(m.getString("id"))
                "message" -> m.getJSONObject("message").let { if (it.optInt("from_user") != store.personId && !it.getJSONArray("read").toString().removeSurrounding("[", "]").split(",").contains(store.personId.toString())) messages(JSONArray().put(it)) }
                "notice" -> notices(JSONArray().put(m.getJSONObject("notice")))
                "sos" -> oneSos(m.getJSONObject("sos"))
            }
            changed()
        } catch (e: org.json.JSONException) { Log.e(TAG, "Unreadable message from the server", e) }
    }

    fun sync(j: JSONObject) {
        val cfg = j.getJSONObject("config")
        if (cfg.toString() != store.config.toString()) { store.config = cfg; onConfig?.let { main.post(it) } }
        Updater.offered(j.optJSONObject("app")); move()
        j.optJSONArray("contacts")?.let { if (it.toString() != store.contacts.toString()) store.contacts = it }
        j.optJSONArray("notices")?.let(::notices)
        j.optJSONArray("suggestions")?.let(::suggestions)
        j.optJSONArray("messages")?.let(::messages)
        j.getJSONArray("pings").each(::pinged)
        val active = ArrayList<JSONObject>().apply { j.getJSONArray("sos").each { add(it) } }
        val mine = active.firstOrNull { it.getInt("user_id") == store.personId }
        if (mine != null) mySosIs(mine)
        else if (store.sosId != null && store.sosSent) mySosEnded()
        val others = active.filter { it.getInt("user_id") != store.personId }
        val gone = alerts.filter { a -> others.none { it.getString("id") == a.getString("id") } }
        alerts = others
        gone.forEach { Notify.sosOver(it.getString("id"), it.getString("name"), null) }
        others.forEach(::incoming)
        if (others.isEmpty()) { Siren.stop(); if (store.silenced.isNotEmpty()) store.silenced = emptySet() }
        if (Updater.forced) Updater.consider()
    }

    private fun oneSos(s: JSONObject) {
        val ended = !s.isNull("ended")
        if (s.getInt("user_id") == store.personId) { if (ended) mySosEnded() else mySosIs(s); return }
        val id = s.getString("id"); val known = alerts.any { it.getString("id") == id }
        alerts = alerts.filter { it.getString("id") != id } + (if (ended) emptyList() else listOf(s))
        if (ended) {
            if (known) Notify.sosOver(id, s.getString("name"), s.optString("ended_by"))
            if (alerts.none { it.getString("id") !in store.silenced }) Siren.stop()
        } else incoming(s)
    }

    private val told = LinkedHashSet<String>()
    /** Arrivals, low batteries and silent phones that this person asked to hear about. */
    private fun notices(list: JSONArray) {
        val ids = JSONArray()
        list.each { n -> val id = n.getLong("id"); ids.put(id); if (told.add("$id ${n.optString("name")}")) Notify.notice(n) } // another name: someone was added to it
        while (told.size > 300) told.remove(told.first())
        if (ids.length() > 0) quietly { Net.post(store.server!!, store.token, "notices/seen", JSONObject().put("ids", ids)) }
    }

    private val heard = LinkedHashSet<Long>()
    private fun messages(list: JSONArray) {
        val ids = JSONArray()
        list.each { m -> val id = m.getLong("id"); if (heard.add(id)) { ids.put(id); if (activeConversation != (if (m.isNull("to_user")) "all" else m.optString("from_user"))) Notify.message(m) } } // an open app shows it by itself
        while (heard.size > 300) heard.remove(heard.first())
        if (ids.length() > 0) try { Net.post(store.server!!, store.token, "messages/seen", JSONObject().put("ids", ids)) }
        catch (e: IOException) { Log.w(TAG, "Message receipt not sent: ${e.message}") }
    }

    private val suggested = HashSet<Long>()
    private fun suggestions(list: JSONArray) = list.each { g ->
        val id = g.getLong("id"); if (suggested.add(id)) Notify.suggest(g)
        quietly { Net.post(store.server!!, store.token, "suggestions/$id", JSONObject().put("answer", "seen")) }
    }
    fun noPlace(id: Long) = handler.post { quietly { Net.post(store.server!!, store.token, "suggestions/$id", JSONObject().put("answer", "no")) } }

    fun offToday(person: Int) = handler.post { quietly { Net.send(store.server!!, store.token, "PUT", "people/$person/off", JSONObject().put("until", "today")) } }

    private fun pinged(p: JSONObject) {
        val id = p.getString("id")
        if (shownPings.add(id)) {
            if (p.optInt("loud") == 1) Ring.start(Ring.Call(id, p.getString("from_name"), p.optString("message"))) else Notify.ping(id, p.getString("from_name"))
            fixNow?.invoke()
        }
        if (shownPings.size > 200) shownPings.remove(shownPings.first())
        quietly { Net.post(store.server!!, store.token, "pings/$id", JSONObject().put("state", "delivered")) }
    }

    fun answerPing(id: String) = handler.post {
        quietly { Net.post(store.server!!, store.token, "pings/$id", JSONObject().put("state", "answered")) }
    }

    // ------------------------------------------------------------ someone else needs help

    private val announced = HashSet<String>()

    private fun incoming(s: JSONObject) {
        val id = s.getString("id")
        if (id in store.silenced || !announced.add(id)) return
        Notify.sos(id, s.getString("name"))
        Siren.start(ctx, Tones.Kind.HELP)
        reply(id, "delivered")
    }

    fun silence(id: String, responding: Boolean) {
        Siren.stop(); Notify.quiet(id)
        handler.post {
            store.silenced = store.silenced + id
            if (responding) reply(id, "responding")
        }
    }

    private fun reply(id: String, state: String, tries: Int = 0) {
        try { oneSos(Net.post(store.server ?: return, store.token, "sos/$id/reply", JSONObject().put("state", state))); changed() }
        catch (_: IOException) { if (tries < 60) handler.postDelayed({ reply(id, state, tries + 1) }, 5000) }
    }

    // ------------------------------------------------------------ I need help

    fun callForHelp(reason: String = "help") {
        if (store.sosId == null) {
            store.sosReason = reason; store.sosAt = System.currentTimeMillis()
            store.sosSent = false; store.sosEnding = false; store.sosId = UUID.randomUUID().toString() }
        changed()
        Net.cancelUploads() // an upload stuck on a bad connection must not hold this up
        handler.postAtFrontOfQueue { pushSos(); onConfig?.let { main.post(it) }; fixNow?.invoke() }
    }

    fun imSafe() {
        store.sosEnding = true; changed()
        handler.post { pushSos() }
    }

    private val retrySos = Runnable { pushSos() }

    /** Keeps trying every few seconds until the server confirms. */
    private fun pushSos() {
        handler.removeCallbacks(retrySos)
        val id = store.sosId ?: return; val server = store.server ?: return
        try {
            if (store.sosEnding) {
                // Even if we never heard back from the first request, the server may have it.
                try { Net.post(server, store.token, "sos/$id/end") } catch (e: HttpError) { if (e.code != 404) throw e }
                mySosEnded()
            } else if (!store.sosSent) {
                val at = lastFix
                val s = Net.post(server, store.token, "sos", JSONObject().put("id", id).put("reason", store.sosReason).apply {
                    if (at != null) { put("lat", at.latitude); put("lon", at.longitude); if (at.hasAccuracy()) put("acc", at.accuracy.toDouble()) }
                })
                if (s.isNull("ended")) mySosIs(s) else mySosEnded()
            }
        } catch (e: HttpError) {
            if (e.code == 401) return disconnected()
            handler.postDelayed(retrySos, 3000)
        } catch (_: IOException) { handler.postDelayed(retrySos, 3000) }
        changed()
    }

    private fun mySosIs(s: JSONObject) {
        val started = store.sosId == null
        store.sosId = s.getString("id"); store.sosSent = true; mySos = s
        if (started) onConfig?.let { main.post(it) }
    }

    private fun mySosEnded() {
        store.sosId = null; store.sosSent = false; store.sosEnding = false; mySos = null
        onConfig?.let { main.post(it) }
        changed()
    }

    // ------------------------------------------------------------ connecting and disconnecting

    fun paired(server: String, reply: JSONObject) {
        queue.clear(); store.clear(); mirror.clear()
        store.server = server; store.person = reply.getString("person"); store.personId = reply.getInt("user_id")
        store.config = reply.getJSONObject("config"); store.token = reply.getString("token")
        lastError = null; fails = 0; notBefore = 0; changed()
    }

    private var asked = -HOUR

    /** The server got a public https address: use it from now on, once it is proven to be the same server. */
    private fun move() {
        val to = store.config.optString("public_url").let(Net::cleanServer) ?: return
        val from = store.server ?: return; val now = SystemClock.elapsedRealtime()
        if (to == from || !to.startsWith("https://") || now - asked < 60_000) return
        asked = now
        val token = store.token
        kotlin.concurrent.thread(name = "pring-move") {
            val same = Net.problem(ctx, to, token, store.personId) == null
            if (same) handler.post { if (store.server == from) changeServer(to) }
        }
    }

    /** The address was checked first; see Net.problem. */
    fun changeServer(to: String) = handler.post { store.server = to; onConfig?.let { main.post(it) }; upload() }

    private fun disconnected() { forget(); Notify.attention(ctx.getString(R.string.was_disconnected)) }

    fun forget() {
        fails = 0; notBefore = 0; Siren.stop(); Ring.answer(); Navigation.clear(); alerts = emptyList(); mySos = null; announced.clear()
        store.clear(); queue.clear(); mirror.clear(); tiles.clear(); refreshed = -REFRESH; days = -HOUR; Widget.redraw(ctx)
        ctx.stopService(Intent(ctx, TrackerService::class.java))
        changed()
    }

    fun unpair() = handler.post {
        quietly { Net.post(store.server!!, store.token, "unpair") }
        forget()
    }

    private inline fun quietly(f: () -> Unit) { try { if (store.paired) f() } catch (e: IOException) { Log.w(TAG, "Request failed: ${e.message}") } }
}

inline fun JSONArray.each(f: (JSONObject) -> Unit) { for (i in 0 until length()) f(getJSONObject(i)) }
