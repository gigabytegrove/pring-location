package com.gigabytegrove.pring

import android.content.Context
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.hardware.TriggerEvent
import android.hardware.TriggerEventListener
import android.location.Location
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sqrt

/**
 * Knows whether the phone is going anywhere, so GPS doesn't have to find the same spot again every few seconds.
 *
 * MOVING  GPS runs, and every position is reported.
 * SEATED  In a pocket or a hand, but not going anywhere. GPS is off; Wi-Fi and the motion sensors watch for a departure.
 * STILL   Lying on a table. Nothing runs but the motion sensors, and the processor may sleep between reports.
 *
 * Getting calmer takes agreement and time. Getting going again takes a single sign.
 */
class Rest(private val now0: Long = 0L) {
    enum class Mode { MOVING, SEATED, STILL }
    companion object {
        const val SETTLE = 60_000L    // this long without a stir before the phone counts as lying still
        const val AGAIN = 15_000L     // after a buzz or a nudge at a spot where it already lay still
        const val SEAT = 120_000L     // this long in one spot, stirring or not, before GPS goes off
        const val LOST = 120_000L     // this long without any position at all: GPS can't see the sky here
        const val CHECK = 300_000L    // a still phone asks Wi-Fi this often whether it is still true
        const val TRUST = 180_000L    // a position is good for this long while the phone stirs
        const val MOVE = .25          // m/s2 of change: far less than picking a phone up or a car pulling away
        const val STEP = 1.2          // m/s2 of change in the total pull: footsteps, but not turning the phone over
        const val STEPS = 6           // in this many different seconds out of ten
        const val DEAF = 5_000L       // a sensor that has gone silent is no witness
    }
    /** The phone has a sensor that notices walking and driving by itself. Without one, only lying still counts. */
    var canSeat = false
    var mode = Mode.MOVING; private set

    private val mean = FloatArray(3); private var pull = 0.0
    private var heard = 0L; private var stirred = now0; private var calmSince = now0; private var searching = now0
    private val steps = ArrayDeque<Long>()
    private var anchor: Location? = null
    private var held: Location? = null
    private var foundAt = 0L; private var renew = false; private var settled = false

    /** The sensor was just asked to speak up again, so its silence until now means nothing. */
    fun listening(now: Long) { heard = max(heard, now) }
    fun deaf(now: Long) = heard == 0L || now - heard > DEAF
    private fun trusted(now: Long) = held != null && (now - foundAt <= TRUST || foundAt >= stirred)

    /** From the motion sensor, some times a second. t: when it was measured, which can be a minute ago after a sleep. True when the mode changed. */
    fun sample(x: Float, y: Float, z: Float, t: Long): Boolean {
        val v = floatArrayOf(x, y, z); val total = sqrt((x * x + y * y + z * z).toDouble())
        if (deaf(t)) { v.copyInto(mean); pull = total; steps.clear(); if (mode == Mode.MOVING) stirred = max(stirred, t) }
        heard = max(heard, t)
        val d = sqrt((0..2).sumOf { ((v[it] - mean[it]) * (v[it] - mean[it])).toDouble() }); val p = abs(total - pull)
        for (i in 0..2) mean[i] += (v[i] - mean[i]) * .05f
        pull += (total - pull) * .05
        if (d < MOVE) return false
        stirred = max(stirred, t)
        if (p >= STEP && t / 1000 != steps.lastOrNull()) { steps.addLast(t / 1000); while (steps.size > STEPS) steps.removeFirst() }
        if (steps.size == STEPS && steps.last() - steps.first() <= 10) { steps.clear(); return going(t) }
        return stir(t)
    }
    private fun stir(t: Long): Boolean {
        if (mode != Mode.STILL) return false
        mode = if (canSeat && trusted(t)) Mode.SEATED else Mode.MOVING
        if (mode == Mode.MOVING) searching = t
        return true
    }

    /** Walking or driving, says a sensor made for noticing exactly that. True when the mode changed. */
    fun going(now: Long): Boolean {
        calmSince = now; stirred = max(stirred, now); renew = true; settled = false
        if (mode == Mode.MOVING) return false
        mode = Mode.MOVING; searching = now
        return true
    }

    /** Someone turned the screen on: back to frequent reports, without waking GPS for it. */
    fun lookedAt(now: Long): Boolean = if (mode == Mode.STILL && canSeat && trusted(now)) { stirred = now; mode = Mode.SEATED; true } else false

    /** A position from GPS or Wi-Fi. True when the mode changed. */
    fun fix(l: Location, now: Long): Boolean {
        val a = anchor; val h = held; foundAt = now
        val worst = max(a?.accuracy ?: 0f, l.accuracy)
        val moved = a == null || h == null || a.distanceTo(l) > 40 + (if (worst <= 100) min(worst, 60f) else worst * 1.5f) || (l.hasSpeed() && l.speed >= 2 && l.accuracy <= 30)
        if (moved) { anchor = l; held = l; return going(now).also { renew = false } }
        if (a!!.accuracy > 100 && l.accuracy < a.accuracy / 2) anchor = l // the first position was only a rough guess
        if (renew || l.accuracy <= h!!.accuracy) { held = l; renew = false } // the best of what was measured here, never something made up
        return false
    }

    /** Looks whether things have calmed down. True when the mode changed. */
    fun settle(now: Long): Boolean {
        val quiet = now - stirred; val calm = now - calmSince
        if (mode != Mode.STILL && !deaf(now) && quiet >= (if (settled) AGAIN else SETTLE)) {
            val known = held != null && foundAt >= stirred && calm >= SETTLE
            if (known || (mode == Mode.MOVING && now - max(max(stirred, searching), foundAt) >= LOST)) { mode = Mode.STILL; settled = true; return true }
        }
        if (mode == Mode.MOVING && canSeat && !deaf(now) && trusted(now) && calm >= SEAT) { mode = Mode.SEATED; return true }
        if (mode == Mode.SEATED && (!canSeat || !trusted(now) || deaf(now))) { mode = Mode.MOVING; searching = now; return true }
        return false
    }

    /** An emergency, or a sensor that can't be believed: GPS on, at once. */
    fun rouse(now: Long) { if (mode != Mode.MOVING) { mode = Mode.MOVING; searching = now }; stirred = max(stirred, now) }

    /** Where the phone still is, as of now. Null when that would be a guess. */
    fun report(now: Long): Location? = held?.takeIf { trusted(now) }?.let { Location(it).apply { time = System.currentTimeMillis(); elapsedRealtimeNanos = SystemClock.elapsedRealtimeNanos(); speed = 0f; removeBearing() } }
}

/** Feeds Rest from the motion sensors, slowly and in batches, which costs next to nothing. */
class Stillness(c: Context, private val rest: Rest, private val changed: () -> Unit) : SensorEventListener {
    private val sm = c.getSystemService(SensorManager::class.java); private val main = Handler(Looper.getMainLooper())
    private val motion: Sensor? = sm.getDefaultSensor(Sensor.TYPE_ACCELEROMETER)
    /** Runs in the motion chip and wakes the processor by itself when someone starts walking or driving. */
    private val going: Sensor? = sm.getDefaultSensor(Sensor.TYPE_SIGNIFICANT_MOTION)
    /** The same for any lasting movement. Fewer phones have it. */
    private val stirring: Sensor? = sm.getDefaultSensor(Sensor.TYPE_MOTION_DETECT)?.takeIf { it.isWakeUpSensor }
    private var armed = false; private var asleep = false; private var stopped = false
    /** The phone may sleep: something will wake it when it is taken along. */
    val wakes get() = going != null && armed

    init { listen(1_000_000); rest.canSeat = going != null }
    private fun listen(late: Int) { motion?.let { sm.registerListener(this, it, 200_000, late, main) } }

    private val taken = object : TriggerEventListener() { override fun onTrigger(e: TriggerEvent?) { main.post { woke(true) } } }
    private val touched = object : TriggerEventListener() { override fun onTrigger(e: TriggerEvent?) { main.post { woke(false) } } }
    private fun woke(leaving: Boolean) {
        if (stopped) return
        Awake.during(20_000); armed = false
        val now = SystemClock.elapsedRealtime()
        if (if (leaving) rest.going(now) else rest.lookedAt(now)) changed() else arm(rest.mode != Rest.Mode.MOVING)
    }

    /** These sensors report once and then have to be asked again. */
    fun arm(on: Boolean) {
        if (on == armed || stopped) return
        if (on) { armed = going != null && ask(sm, taken, going); stirring?.let { ask(sm, touched, it) }; if (going != null && !armed) rest.canSeat = false }
        else { going?.let { sm.cancelTriggerSensor(taken, it) }; stirring?.let { sm.cancelTriggerSensor(touched, it) }; armed = false }
    }

    /** While the processor sleeps the chip collects the readings, and hands them over with the next report. */
    fun sleep(on: Boolean) { if (on != asleep) { asleep = on; sm.unregisterListener(this); listen(if (on) 60_000_000 else 1_000_000) } }
    fun catchUp() { if (asleep) sm.flush(this) }

    override fun onSensorChanged(e: SensorEvent) {
        val now = SystemClock.elapsedRealtime(); val t = e.timestamp / 1_000_000
        if (rest.sample(e.values[0], e.values[1], e.values[2], if (t in now - 120_000..now) t else now)) changed() // some phones count from another moment
    }
    override fun onAccuracyChanged(s: Sensor?, a: Int) = Unit
    fun stop() { arm(false); stopped = true; sm.unregisterListener(this) }

    companion object {
        @androidx.annotation.VisibleForTesting
        var ask: (SensorManager, TriggerEventListener, Sensor) -> Boolean = { m, l, s -> m.requestTriggerSensor(l, s) }
    }
}
