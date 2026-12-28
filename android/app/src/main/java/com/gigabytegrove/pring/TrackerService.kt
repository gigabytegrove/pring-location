package com.gigabytegrove.pring

import android.app.AlarmManager
import android.app.Service
import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.BroadcastReceiver
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.ServiceInfo
import android.location.Location
import android.location.LocationManager
import android.net.ConnectivityManager
import android.net.Network
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.SystemClock
import android.text.format.DateUtils
import android.util.Log
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import androidx.core.location.LocationManagerCompat
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener

/** Works out how often to ask for a location: fastest during a call for help, optionally slower while staying put. */
class Pace {
    private var anchor: Location? = null
    private var since = 0L

    fun moved(l: Location, now: Long) {
        val a = anchor
        if (a == null || a.distanceTo(l) > 50 + minOf(l.accuracy, 50f)) { anchor = l; since = now }
    }
    /** The phone is on its way, long before it has covered any distance. */
    fun going(now: Long) { since = now }

    fun interval(s: Store, now: Long): Long {
        val normal = s.seconds("ping_interval_s", 15)
        if (s.sosId != null) return minOf(normal, s.seconds("sos_interval_s", 5))
        val still = anchor != null && now - since >= s.seconds("stationary_after_s", 300)
        return if (still) maxOf(normal, s.seconds("stationary_interval_s", 15)) else normal
    }

    /** For a phone lying still. A little early, because proxies hang up on a connection that says nothing for a full minute. */
    fun resting(s: Store): Long {
        val normal = s.seconds("ping_interval_s", 15); val rest = s.seconds("rest_interval_s", 60)
        return minOf(54_000, if (rest <= normal) normal else rest * 9 / 10)
    }
}

class TrackerService : Service() {
    private val main = Handler(Looper.getMainLooper())
    private val pace = Pace()
    private lateinit var locator: Locator
    private lateinit var motion: Motion
    private var interval = 0L
    private var up = false
    private val rest = Rest()
    private lateinit var stillness: Stillness
    private var mode = Rest.Mode.MOVING; private var asleep = false; private var checked = 0L; private var asked = false
    private val state: () -> Unit = { retune() }

    override fun onBind(i: Intent?): IBinder? = null

    override fun onStartCommand(i: Intent?, flags: Int, startId: Int): Int {
        try {
            ServiceCompat.startForeground(this, Notify.TRACKING_ID, Notify.tracking(), ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION)
        } catch (e: Exception) { // SecurityException, or ForegroundServiceStartNotAllowedException on Android 12+
            Log.w("Pring", "Android did not let sharing start", e)
            stopSelf(); return START_NOT_STICKY
        }
        if (!Engine.store.paired) { stopSelf(); return START_NOT_STICKY }
        if (up) return START_STICKY
        up = true; running = true
        Notify.clearAttention()
        Awake.always(true)
        motion = Motion(this) { locator.now(); main.postDelayed({ if (up) locator.now() }, 12_000) }
        locator = Locator.create(this, ::located)
        stillness = Stillness(this, rest) { retune() }
        Engine.onConfig = ::retune; Engine.watch(state)
        Engine.fixNow = { Awake.during(25_000); main.post { if (up) { asked = true; locator.now() } } }
        Engine.uploaded = { main.post(::alive) }
        ContextCompat.registerReceiver(this, screen, IntentFilter(Intent.ACTION_SCREEN_ON), ContextCompat.RECEIVER_NOT_EXPORTED)
        getSystemService(ConnectivityManager::class.java).registerDefaultNetworkCallback(net)
        retune(); connect(); nextAt = SystemClock.elapsedRealtime(); tick()
        Watchdog.schedule(this)
        return START_STICKY
    }

    private fun located(l: Location) {
        if (!up) return
        val now = SystemClock.elapsedRealtime()
        pace.moved(l, now); motion.moved(l); rest.fix(l, now)
        // While resting the clock below reports. Someone who asked gets an answer at once.
        if (mode == Rest.Mode.MOVING || rest.mode == Rest.Mode.MOVING) Engine.onFix(l) else if (asked) rest.report(now)?.let { Engine.onFix(it) }
        asked = false; retune()
    }

    /** In an emergency GPS and the processor stay on, whoever's emergency it is. */
    private fun emergency() = Engine.store.sosId != null || Crash.until != 0L
    private fun mayRest() = !emergency() && Access.fineLocation(this) && LocationManagerCompat.isLocationEnabled(getSystemService(LocationManager::class.java))

    /** The processor may sleep only if something will wake it: the motion chip, the clock and the network. Android promises the last two to apps freed from battery limits. */
    private fun maySleep() = mode == Rest.Mode.STILL && punctual && stillness.wakes && Access.battery(this) && Engine.alerts.isEmpty() && Ring.now == null && Engine.visible == 0

    /** Puts GPS, the motion sensors, the clock and the processor in the state that fits what the phone is doing. Safe to call at any time. */
    private fun retune() {
        if (!up) return
        val now = SystemClock.elapsedRealtime()
        if (asleep && rest.mode != Rest.Mode.STILL) rest.listening(now)
        if (!mayRest() || (!asleep && rest.mode == Rest.Mode.STILL && rest.deaf(now))) rest.rouse(now) else rest.settle(now)
        val was = mode; mode = rest.mode
        if (mode == Rest.Mode.MOVING && was != mode) pace.going(now)
        val want = if (mode == Rest.Mode.STILL) pace.resting(Engine.store) else pace.interval(Engine.store, now)
        if (want != interval || mode != was) {
            when (mode) { Rest.Mode.MOVING -> locator.start(want); Rest.Mode.SEATED -> if (was != mode) locator.start(WATCH, precise = false); Rest.Mode.STILL -> locator.stop() }
            if (mode == Rest.Mode.STILL && was != mode) checked = now
        }
        stillness.arm(mode != Rest.Mode.MOVING)
        val sleep = maySleep(); val turned = sleep != asleep; asleep = sleep
        if (turned) { stillness.sleep(sleep); rest.listening(now) }
        if (!sleep) Awake.always(true)
        if (turned || want != interval) { interval = want; nextAt = if (nextAt == 0L) now else minOf(maxOf(nextAt, now), now + want); arm() }
        if (sleep && Awake.always) { Awake.during(3_000); Awake.always(false) } // the clock is set, so now it may
        if (turned && !sleep) keepAlive()
        Engine.power = if (sleep) "asleep" else mode.name.lowercase()
        if (connected != null && connected != Engine.store.server) connect() // the server moved to a new address
    }

    // ---- the clock: one report every interval, also while the processor sleeps in between

    private var nextAt = 0L
    private val alarms by lazy { getSystemService(AlarmManager::class.java) }
    private val awake = Runnable { tick() }
    /** Some phone makers postpone the clock even for apps freed from battery limits. Seen once, this phone doesn't sleep between reports any more. */
    private var punctual = true
    private val asleepTick = AlarmManager.OnAlarmListener {
        if (SystemClock.elapsedRealtime() - nextAt > LATE) { punctual = false; Log.w("Pring", "The alarm clock came late; staying awake from now on") }
        tick()
    }
    private fun arm() {
        main.removeCallbacks(awake); alarms.cancel(asleepTick)
        if (asleep) alarms.setExact(AlarmManager.ELAPSED_REALTIME_WAKEUP, nextAt, "pring:report", asleepTick, main)
        else main.postDelayed(awake, maxOf(0, nextAt - SystemClock.elapsedRealtime()))
    }

    private fun tick() {
        if (!up) return
        Awake.reporting(); stillness.catchUp()
        val now = SystemClock.elapsedRealtime(); nextAt = now + maxOf(interval, 1_000)
        retune()
        if (mode != Rest.Mode.MOVING) {
            val here = rest.report(now)
            if (here != null) Engine.onFix(here)
            if (mode == Rest.Mode.STILL && now - checked >= Rest.CHECK) { checked = now; Awake.during(12_000); locator.check() }
            Engine.heartbeat(interval, now = here == null)
        } else Engine.heartbeat(interval)
        if (socket == null && now >= reconnectAt) connect()
        Engine.handler.post { Awake.reported() } // runs once the report above is through
        arm()
    }

    // ---- live connection, for instant pings and alarms

    private var socket: WebSocket? = null
    private var connected: String? = null
    private var backoff = 1000L; private var reconnectAt = 0L
    private val reconnect = Runnable { connect() }

    /** Reports over the connection keep it alive. Only when they are far apart, or go another way, does it need a word of its own. */
    private var saidAt = 0L; private var heardAt = 0L
    private val keep = Runnable { alive() }
    private fun keepAlive() { main.removeCallbacks(keep); if (!asleep) main.postDelayed(keep, 40_000) } // proxies drop a connection that is silent for a minute
    private fun alive() {
        if (!up) return
        val now = SystemClock.elapsedRealtime(); keepAlive()
        val s = socket ?: return
        if (saidAt > heardAt && now - saidAt >= 10_000) return connect() // no answer to the last one
        if (now - maxOf(saidAt, heardAt) < 35_000) return
        saidAt = now; s.send(ALIVE)
    }

    /** The widget is only worth refreshing when someone can see it. */
    private val screen = object : BroadcastReceiver() { override fun onReceive(c: Context, i: Intent) {
        if (rest.lookedAt(SystemClock.elapsedRealtime())) retune()
        Engine.handler.post { Engine.keepCopy() }
    } }

    private fun connect() {
        main.removeCallbacks(reconnect)
        val server = Engine.store.server ?: return; val token = Engine.store.token ?: return
        if (!up) return
        Live.close(null); socket?.cancel(); connected = server; saidAt = 0; heardAt = SystemClock.elapsedRealtime(); keepAlive()
        socket = Net.socket(server, token, object : WebSocketListener() {
            override fun onMessage(webSocket: WebSocket, text: String) {
                val answer = Live.answer(text)
                if (!answer) Awake.during(30_000) // before anything else: the processor may only be up for this message
                main.post { if (webSocket === socket) {
                    val first = backoff != 1000L; heardAt = SystemClock.elapsedRealtime(); backoff = 1000
                    if (first && Engine.lastError != null) Engine.handler.post { Engine.upload() } // the server is back
                } }
                if (answer || text == ALIVE) return
                if (LIVE in text) Live.open(webSocket)
                Engine.onMessage(text)
            }
            override fun onClosing(webSocket: WebSocket, code: Int, reason: String) { webSocket.close(1000, null); lost(webSocket, code) }
            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) = lost(webSocket, response?.code ?: 0)
        })
    }

    private fun lost(ws: WebSocket, code: Int) { main.post {
        if (ws !== socket || !up) return@post
        socket = null; Live.close(ws); Awake.during(10_000)
        if (code == 4401) Engine.handler.post { Engine.upload() } // confirms whether this phone was really disconnected
        reconnectAt = SystemClock.elapsedRealtime() + backoff; main.postDelayed(reconnect, backoff)
        backoff = minOf(backoff * 2, if (mode == Rest.Mode.STILL) 5 * 60_000L else 60_000L)
    } }

    private val net = object : ConnectivityManager.NetworkCallback() {
        override fun onAvailable(network: Network) { Awake.during(20_000); main.post { backoff = 1000; connect() }; Engine.handler.post { Engine.upload() } }
    }

    override fun onDestroy() {
        if (up) {
            up = false; running = false
            Engine.onConfig = null; Engine.fixNow = null; Engine.uploaded = null; Engine.power = ""; Engine.unwatch(state)
            unregisterReceiver(screen); stillness.stop()
            main.removeCallbacksAndMessages(null); alarms.cancel(asleepTick); Live.close(null)
            motion.stop(); locator.stop(); socket?.cancel()
            getSystemService(ConnectivityManager::class.java).unregisterNetworkCallback(net)
            Awake.release()
        }
        super.onDestroy()
    }

    companion object {
        private const val ALIVE = """{"type":"alive"}"""
        private const val LIVE = "\"live\":1"
        private const val LATE = 45_000L
        private const val WATCH = 30_000L // how often Wi-Fi is asked while someone sits somewhere
        @Volatile private var running = false
        /** Starts sharing if everything it needs is in place; otherwise tells the server and the person why not. */
        fun start(c: Context, visible: Boolean = false) {
            if (!Engine.store.paired) return
            if (!Access.fineLocation(c) || !(visible || Access.background(c))) {
                Engine.handler.post { Engine.upload() }
                Notify.attention(c.getString(R.string.need_location)); return
            }
            if (running) return // asking again would only bring the notification back
            try { ContextCompat.startForegroundService(c, Intent(c, TrackerService::class.java)) }
            catch (e: IllegalStateException) { Notify.attention(c.getString(R.string.need_battery)) }
        }

        fun statusText(c: Context): String {
            val e = Engine
            e.lastError?.let { n -> val q = e.queue.size(); return if (q > 0) c.getString(R.string.status_waiting, n, q) else n }
            if (e.lastUpload == 0L) return c.getString(R.string.starting)
            val wall = System.currentTimeMillis() - (SystemClock.elapsedRealtime() - e.lastUpload)
            return c.getString(R.string.status_ok, DateUtils.formatDateTime(c, wall, DateUtils.FORMAT_SHOW_TIME))
        }
    }
}

/** Brings sharing back if Android or a phone maker's battery manager stopped it. */
class Watchdog : JobService() {
    override fun onStartJob(p: JobParameters?): Boolean { TrackerService.start(this); return false }
    override fun onStopJob(p: JobParameters?) = false

    companion object {
        fun schedule(c: Context) {
            val js = c.getSystemService(JobScheduler::class.java)
            if (js.getPendingJob(1) == null) js.schedule(JobInfo.Builder(1, ComponentName(c, Watchdog::class.java)).setPeriodic(15 * 60_000L).setPersisted(true).build())
        }
    }
}

class BootReceiver : BroadcastReceiver() {
    override fun onReceive(c: Context, i: Intent) { Notify.updated(); TrackerService.start(c) }
}
