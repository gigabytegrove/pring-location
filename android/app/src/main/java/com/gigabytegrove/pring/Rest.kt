package com.gigabytegrove.pring

import android.content.Context
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.location.Location
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sqrt

/**
 * Knows when the phone is lying still, so GPS doesn't have to find the same spot again every few seconds. Reports go on as often as
 * ever. Resting takes two witnesses for a full minute, GPS and the motion sensor; ending it takes only one, at the first movement.
 */
class Rest {
    companion object {
        const val SETTLE = 60_000L    // this long without moving before GPS may pause
        const val CHECK = 120_000L    // and even then GPS is asked this often whether it is still true
        const val MOVE = .25          // m/s2 besides gravity: far less than picking a phone up or a car pulling away
        const val DEAF = 5_000L       // a sensor that has gone silent is no witness
    }
    private val mean = FloatArray(3)
    private var heard = 0L; private var stillSince = 0L; private var calmSince = 0L
    private var anchor: Location? = null
    private var held: Location? = null
    var resting = false; private set

    fun deaf(now: Long) = heard == 0L || now - heard > DEAF

    /** From the motion sensor, some times a second. True when this ends a rest. */
    fun sample(x: Float, y: Float, z: Float, now: Long): Boolean {
        val v = floatArrayOf(x, y, z)
        if (deaf(now)) { v.copyInto(mean); stillSince = now }
        heard = now
        val d = sqrt((0..2).sumOf { ((v[it] - mean[it]) * (v[it] - mean[it])).toDouble() })
        for (i in 0..2) mean[i] += (v[i] - mean[i]) * .05f
        if (d < MOVE) return false
        stillSince = now
        return wake()
    }

    /** From GPS. True when this ends a rest. */
    fun fix(l: Location, now: Long): Boolean {
        val a = anchor; val h = held
        val moved = a == null || h == null || a.distanceTo(l) > 40 + min(max(a.accuracy, l.accuracy), 60f) || (l.hasSpeed() && l.speed >= 2 && l.accuracy <= 30)
        if (moved) { anchor = l; held = l; calmSince = now; return wake() }
        if (l.accuracy <= h!!.accuracy) held = l // the best of what was measured here, never something made up
        return false
    }

    fun begin(now: Long): Boolean {
        val h = held
        if (resting || h == null || h.accuracy > 100 || deaf(now) || now - stillSince < SETTLE || now - calmSince < SETTLE) return false
        resting = true; return true
    }
    fun wake(): Boolean { val was = resting; resting = false; return was }

    /** Where the phone still is, as of now. */
    fun report(): Location = Location(held!!).apply { time = System.currentTimeMillis(); elapsedRealtimeNanos = SystemClock.elapsedRealtimeNanos(); speed = 0f; removeBearing() }
}

/** Feeds Rest from the motion sensor, slowly and in small batches, which costs next to nothing. */
class Stillness(c: Context, private val rest: Rest, private val moved: () -> Unit) : SensorEventListener {
    private val sm = c.getSystemService(SensorManager::class.java)
    init { sm.getDefaultSensor(Sensor.TYPE_ACCELEROMETER)?.let { sm.registerListener(this, it, 200_000, 1_000_000, Handler(Looper.getMainLooper())) } }
    override fun onSensorChanged(e: SensorEvent) { if (rest.sample(e.values[0], e.values[1], e.values[2], SystemClock.elapsedRealtime())) moved() }
    override fun onAccuracyChanged(s: Sensor?, a: Int) = Unit
    fun stop() = sm.unregisterListener(this)
}
