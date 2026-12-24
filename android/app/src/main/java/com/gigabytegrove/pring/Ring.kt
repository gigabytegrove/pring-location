package com.gigabytegrove.pring

import android.content.Context
import android.media.AudioManager
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.WindowManager
import androidx.core.view.isVisible
import com.gigabytegrove.pring.databinding.ActivityRingBinding

/** Makes a phone heard that is on silent: an urgent ping with a message, or a lost phone. */
object Ring {
    data class Call(val id: String, val from: String, val message: String)
    const val MAX = 2 * 60_000L
    private val main = Handler(Looper.getMainLooper())
    @Volatile var now: Call? = null; private set
    private val giveUp = Runnable { stop(answered = false, missed = true) }
    private var before: Int? = null

    fun start(c: Call) { main.post {
        now = c; main.removeCallbacks(giveUp); main.postDelayed(giveUp, MAX)
        loudest(); Ringer.start(Engine.ctx, if (c.message.isEmpty()) Tones.Kind.FIND else Tones.Kind.RING); Notify.ring(c); Engine.refreshScreens()
    } }
    /** The server says the sender stopped it. */
    fun cancel(id: String) { main.post { if (now?.id == id) stop(answered = false) } }
    fun answer() { main.post { stop(answered = true) } }

    private fun stop(answered: Boolean, missed: Boolean = false) {
        val c = now ?: return
        now = null; main.removeCallbacks(giveUp); Ringer.stop(); restore(); Notify.ringOver(c, missed)
        if (answered) Engine.answerPing(c.id)
        Engine.refreshScreens()
    }

    private fun audio() = Engine.ctx.getSystemService(Context.AUDIO_SERVICE) as AudioManager
    private fun loudest() { try {
        val a = audio(); if (before == null) before = a.getStreamVolume(AudioManager.STREAM_ALARM)
        a.setStreamVolume(AudioManager.STREAM_ALARM, a.getStreamMaxVolume(AudioManager.STREAM_ALARM), 0)
    } catch (_: SecurityException) { } } // some Do Not Disturb settings forbid it; it still rings at the volume that is set
    private fun restore() { try { before?.let { audio().setStreamVolume(AudioManager.STREAM_ALARM, it, 0) } } catch (_: SecurityException) { }; before = null }
}

class RingActivity : Screen() {
    private lateinit var b: ActivityRingBinding
    override fun onCreate(s: Bundle?) {
        super.onCreate(s)
        if (android.os.Build.VERSION.SDK_INT >= 27) { setShowWhenLocked(true); setTurnScreenOn(true) }
        else @Suppress("DEPRECATION") window.addFlags(WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED or WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        b = ActivityRingBinding.inflate(layoutInflater); show(b.root)
        b.ok.setOnClickListener { Ring.answer() }
    }
    override fun draw() {
        val c = Ring.now ?: run { finish(); return }
        b.title.text = getString(if (c.message.isEmpty()) R.string.ring_find else R.string.ring_title, c.from)
        b.message.text = c.message; b.message.isVisible = c.message.isNotEmpty()
    }
}
