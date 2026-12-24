package com.gigabytegrove.pring

import android.annotation.SuppressLint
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
import android.os.PowerManager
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

    fun interval(s: Store, now: Long): Long {
        val normal = s.seconds("ping_interval_s", 15)
        if (s.sosId != null) return minOf(normal, s.seconds("sos_interval_s", 5))
        val still = anchor != null && now - since >= s.seconds("stationary_after_s", 300)
        return if (still) maxOf(normal, s.seconds("stationary_interval_s", 15)) else normal
    }
}

class TrackerService : Service() {
    private val main = Handler(Looper.getMainLooper())
    private val pace = Pace()
    private lateinit var locator: Locator
    private lateinit var motion: Motion
    private var wake: PowerManager.WakeLock? = null
    private var interval = 0L
    private var up = false
    private val rest = Rest()
    private lateinit var stillness: Stillness
    private var paused = false; private var checked = 0L; private var asked = false

    override fun onBind(i: Intent?): IBinder? = null

    @SuppressLint("WakelockTimeout") // held for as long as sharing is on; released in onDestroy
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
        wake = getSystemService(PowerManager::class.java).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "pring:tracking").apply { acquire() }
        motion = Motion(this) { locator.now(); main.postDelayed({ if (up) locator.now() }, 12_000) }
        locator = Locator.create(this, ::located)
        stillness = Stillness(this, rest) { retune(); locator.now() }
        Engine.onConfig = ::retune
        Engine.fixNow = { main.post { if (up) { asked = true; locator.now() } } }
        Engine.uploaded = { main.post(::alive) }
        ContextCompat.registerReceiver(this, screen, IntentFilter(Intent.ACTION_SCREEN_ON), ContextCompat.RECEIVER_NOT_EXPORTED)
        getSystemService(ConnectivityManager::class.java).registerDefaultNetworkCallback(net)
        retune(); connect(); main.post(tick)
        Watchdog.schedule(this)
        return START_STICKY
    }

    private fun located(l: Location) {
        if (!up) return
        val now = SystemClock.elapsedRealtime()
        pace.moved(l, now); motion.moved(l); rest.fix(l, now); rest.begin(now)
        // While resting the clock below reports. Someone who asked gets an answer at once.
        if (!paused || !rest.resting) Engine.onFix(l) else if (asked) Engine.onFix(rest.report())
        asked = false; main.post(::retune)
    }

    /** GPS may pause while the phone lies still, but never in an emergency, and never on the word of a sensor that went silent. */
    private fun mayPause() = rest.resting && !rest.deaf(SystemClock.elapsedRealtime()) && Engine.store.sosId == null && Crash.until == 0L &&
        LocationManagerCompat.isLocationEnabled(getSystemService(LocationManager::class.java)) && Access.fineLocation(this)

    private fun retune() {
        if (!up) return
        val want = pace.interval(Engine.store, SystemClock.elapsedRealtime()); val pause = mayPause()
        if (want != interval || pause != paused) {
            if (pause && !paused) checked = SystemClock.elapsedRealtime()
            interval = want; paused = pause
            if (pause) locator.stop() else { rest.wake(); locator.start(want) }
        }
        if (connected != null && connected != Engine.store.server) connect() // the server moved to a new address
    }

    private val tick = object : Runnable {
        override fun run() {
            if (!up) return
            retune()
            if (paused) {
                Engine.onFix(rest.report()); val now = SystemClock.elapsedRealtime()
                if (now - checked >= Rest.CHECK) { checked = now; locator.now() }
            }
            Engine.heartbeat(interval)
            main.postDelayed(this, interval)
        }
    }

    // ---- live connection, for instant pings and alarms

    private var socket: WebSocket? = null
    private var connected: String? = null
    private var backoff = 1000L
    private val reconnect = Runnable { connect() }

    /** Shows the connection is alive right after an upload, while the radio is on anyway. Pings at their own pace would wake it in between. */
    private var saidAt = 0L; private var heardAt = 0L
    private val keep = Runnable { alive() }
    private fun alive() {
        if (!up) return
        val now = SystemClock.elapsedRealtime()
        main.removeCallbacks(keep); main.postDelayed(keep, 40_000) // proxies drop a connection that is silent for a minute
        val s = socket ?: return
        if (saidAt > heardAt && now - saidAt >= 10_000) return connect() // no answer to the last one
        if (now - saidAt < 10_000) return
        saidAt = now; s.send(ALIVE)
    }

    /** The widget is only worth refreshing when someone can see it. */
    private val screen = object : BroadcastReceiver() { override fun onReceive(c: Context, i: Intent) { Engine.handler.post { Engine.keepCopy() } } }

    private fun connect() {
        main.removeCallbacks(reconnect)
        val server = Engine.store.server ?: return; val token = Engine.store.token ?: return
        if (!up) return
        socket?.cancel(); connected = server; saidAt = 0; heardAt = 0
        main.removeCallbacks(keep); main.postDelayed(keep, 40_000)
        socket = Net.socket(server, token, object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) { main.post { if (webSocket === socket) backoff = 1000 } }
            override fun onMessage(webSocket: WebSocket, text: String) {
                main.post { if (webSocket === socket) heardAt = SystemClock.elapsedRealtime() }
                if (text != ALIVE) Engine.onMessage(text)
            }
            override fun onClosing(webSocket: WebSocket, code: Int, reason: String) { webSocket.close(1000, null); lost(webSocket, code) }
            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) = lost(webSocket, response?.code ?: 0)
        })
    }

    private fun lost(ws: WebSocket, code: Int) { main.post {
        if (ws !== socket || !up) return@post
        socket = null
        if (code == 4401) Engine.handler.post { Engine.upload() } // confirms whether this phone was really disconnected
        main.postDelayed(reconnect, backoff); backoff = minOf(backoff * 2, 30_000)
    } }

    private val net = object : ConnectivityManager.NetworkCallback() {
        override fun onAvailable(network: Network) { main.post { backoff = 1000; connect() }; Engine.handler.post { Engine.upload() } }
    }

    override fun onDestroy() {
        if (up) {
            up = false; running = false
            Engine.onConfig = null; Engine.fixNow = null; Engine.uploaded = null
            unregisterReceiver(screen); stillness.stop()
            main.removeCallbacksAndMessages(null)
            motion.stop(); locator.stop(); socket?.cancel()
            getSystemService(ConnectivityManager::class.java).unregisterNetworkCallback(net)
            wake?.release()
        }
        super.onDestroy()
    }

    companion object {
        private const val ALIVE = """{"type":"alive"}"""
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
