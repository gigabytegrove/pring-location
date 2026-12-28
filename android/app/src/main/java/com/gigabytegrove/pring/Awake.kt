package com.gigabytegrove.pring

import android.annotation.SuppressLint
import android.content.Context
import android.os.PowerManager
import android.os.SystemClock

/**
 * Keeps the processor on exactly as long as there is something to do. While the phone is moving that is all the time. While it lies
 * still, it is a moment for each report and for whatever the server sends; in between the phone may sleep.
 */
@SuppressLint("WakelockTimeout") // "steady" has no limit of its own: TrackerService lets go of it when the phone lies still or sharing stops
object Awake {
    private var steady: PowerManager.WakeLock? = null
    private var report: PowerManager.WakeLock? = null
    private var event: PowerManager.WakeLock? = null
    private var until = 0L

    @Synchronized fun init(c: Context) {
        val pm = c.getSystemService(PowerManager::class.java)
        fun lock(name: String) = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "pring:$name").apply { setReferenceCounted(false) }
        steady = lock("tracking"); report = lock("report"); event = lock("event")
    }
    val always @Synchronized get() = steady?.isHeld == true
    @Synchronized fun always(on: Boolean) { steady?.let { if (on && !it.isHeld) it.acquire() else if (!on && it.isHeld) it.release() } }

    /** From the start of a report until everything it caused is done, and never longer than the slowest request. */
    @Synchronized fun reporting() { report?.acquire(45_000) }
    @Synchronized fun reported() { report?.let { if (it.isHeld) it.acquire(1_500) } }

    /** Something came in or is under way. A longer time that was asked for earlier still counts. */
    @Synchronized fun during(ms: Long) {
        val now = SystemClock.elapsedRealtime(); until = maxOf(until, now + ms); event?.acquire(until - now)
    }
    @Synchronized fun release() { until = 0; listOf(steady, report, event).forEach { if (it?.isHeld == true) it.release() } }
}
