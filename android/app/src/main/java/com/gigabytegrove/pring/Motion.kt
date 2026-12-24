package com.gigabytegrove.pring

import android.app.KeyguardManager
import android.content.Context
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.location.Location
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.os.SystemClock
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.sqrt

/**
 * Judges driving from GPS speed and the motion sensor together. A phone sliding on a seat looks like braking to the sensor
 * alone, and GPS alone is too slow, so an event counts only when both agree. No Android classes, so it can be tested.
 */
class DriveLogic(private val event: (kind: String, value: Double) -> Unit, private val crash: () -> Unit) {
    companion object {
        const val DRIVING = 6.7      // m/s, 15 mph
        const val CRASH_FROM = 11.2  // m/s, 25 mph
        const val JOLT = 3.0         // m/s2 sideways or lengthways, held for JOLT_MS
        const val JOLT_MS = 500L
        const val CHANGE = 4.0       // m/s gained or lost between two positions
        const val STOP_WINDOW = 75_000L
    }
    var impact = 35.0                // m/s2, about 3.6 g
    var watchCrash = false
    private var speed = 0.0; private var speedAt = 0L; private var fastAt = -1_000_000L; private var topAt = -1_000_000L
    private var smooth = 0.0; private var joltSince = 0L; private var jolted = false; private var lastSample = 0L
    private var hitAt = 0L
    private var screen = 0.0

    fun driving(now: Long) = now - fastAt < 180_000

    fun fix(now: Long, v: Double, screenOn: Boolean) {
        val gap = now - speedAt; val change = v - speed
        if (speedAt > 0 && gap in 1..40_000 && jolted && abs(change) >= CHANGE) event(if (change < 0) "brake" else "accel", abs(change))
        jolted = false
        if (screenOn && v >= DRIVING && gap in 1..40_000) screen += gap / 1000.0
        if (screen >= 60 || (screen >= 10 && (!screenOn || v < DRIVING))) { event("phone", screen); screen = 0.0 }
        if (v >= DRIVING) fastAt = now
        if (v >= CRASH_FROM) topAt = now
        if (hitAt > 0) when {
            now - hitAt > STOP_WINDOW -> hitAt = 0
            now - hitAt >= 8_000 && v >= DRIVING -> hitAt = 0   // still driving: it was the phone, not the car
            now - hitAt >= 8_000 && v < 2 -> { hitAt = 0; crash() }
        }
        speed = v; speedAt = now
    }

    /** sideways = across gravity; total = everything but gravity. */
    fun motion(now: Long, sideways: Double, total: Double): Boolean {
        val dt = if (lastSample == 0L) 20 else (now - lastSample).coerceIn(1, 200); lastSample = now
        smooth += (sideways - smooth) * (dt / 250.0).coerceAtMost(1.0)
        if (smooth >= JOLT) { if (joltSince == 0L) joltSince = now; if (now - joltSince >= JOLT_MS) jolted = true } else joltSince = 0
        if (watchCrash && total >= impact && hitAt == 0L && now - topAt < 40_000) { hitAt = now; return true }
        return false
    }
}

/** Runs the motion sensor only while the phone is actually driving somewhere. */
class Motion(private val c: Context, private val hurry: () -> Unit) : SensorEventListener {
    private val sm = c.getSystemService(SensorManager::class.java)
    private val sensor: Sensor? = sm.getDefaultSensor(Sensor.TYPE_ACCELEROMETER)
    private val main = Handler(Looper.getMainLooper())
    private val logic = DriveLogic({ kind, value -> Engine.driveEvent(kind, value) }, { Crash.suspected() })
    private val g = FloatArray(3)
    private var on = false

    fun moved(l: Location) {
        if (!l.hasSpeed()) return
        val now = SystemClock.elapsedRealtime()
        val reports = Engine.store.config.optBoolean("driving_reports", true)
        logic.watchCrash = Engine.store.crash
        val screen = c.getSystemService(PowerManager::class.java).isInteractive && !c.getSystemService(KeyguardManager::class.java).isKeyguardLocked
        logic.fix(now, l.speed.toDouble(), reports && screen)
        val want = sensor != null && (reports || logic.watchCrash) && logic.driving(now)
        if (want && !on) {
            // Some sensors top out below a real impact; hitting the ceiling is then the best sign there is.
            logic.impact = minOf(35.0, max(15.0, sensor!!.maximumRange * .85 - 9.8))
            g.fill(0f); on = sm.registerListener(this, sensor, 20_000, 200_000, main)
        } else if (!want && on) stop()
    }
    fun stop() { if (on) sm.unregisterListener(this); on = false }

    override fun onSensorChanged(e: SensorEvent) {
        val v = e.values
        if (g[0] == 0f && g[1] == 0f && g[2] == 0f) v.copyInto(g, 0, 0, 3)
        for (i in 0..2) g[i] += (v[i] - g[i]) * .02f
        val gl = sqrt(g[0] * g[0] + g[1] * g[1] + g[2] * g[2]).coerceAtLeast(.1f)
        val x = v[0] - g[0]; val y = v[1] - g[1]; val z = v[2] - g[2]
        val total = sqrt(x * x + y * y + z * z); val down = (x * g[0] + y * g[1] + z * g[2]) / gl
        if (logic.motion(e.timestamp / 1_000_000, sqrt(max(0f, total * total - down * down)).toDouble(), total.toDouble())) hurry()
    }
    override fun onAccuracyChanged(s: Sensor?, a: Int) = Unit

    companion object { fun possible(c: Context) = c.getSystemService(SensorManager::class.java).getDefaultSensor(Sensor.TYPE_ACCELEROMETER) != null }
}

/** Half a minute to say "I'm OK" before the family is called. Runs here, not in the screen, so closing the screen changes nothing. */
object Crash {
    const val SECONDS = 30
    private val main = Handler(Looper.getMainLooper())
    @Volatile var until = 0L; private set
    private val send = Runnable { call() }

    fun suspected() { main.post {
        if (until != 0L || Engine.store.sosId != null) return@post
        until = SystemClock.elapsedRealtime() + SECONDS * 1000L
        Notify.crash(); Siren.start(Engine.ctx, Tones.Kind.CRASH)
        main.postDelayed(send, SECONDS * 1000L)
    } }
    fun fine() { main.removeCallbacks(send); until = 0; Siren.stop(); Notify.crashOver() }
    fun call() { if (until == 0L) return; fine(); Engine.callForHelp("crash") }
}
