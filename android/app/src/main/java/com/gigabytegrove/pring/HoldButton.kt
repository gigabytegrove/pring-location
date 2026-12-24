package com.gigabytegrove.pring

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.util.AttributeSet
import android.view.HapticFeedbackConstants
import android.view.KeyEvent
import android.view.MotionEvent
import android.view.accessibility.AccessibilityManager
import androidx.appcompat.widget.AppCompatButton

/** Fires only after being held for two seconds, filling up as it goes. Letting go early cancels. */
class HoldButton(c: Context, a: AttributeSet?) : AppCompatButton(c, a) {
    var onHeld: (() -> Unit)? = null
    private var since = 0L
    private var fired = false
    private val fill = Paint(Paint.ANTI_ALIAS_FLAG)
    private val shape = Path()

    init { background = null; stateListAnimator = null; setTextColor(Color.WHITE); isAllCaps = false }

    private fun begin() { if (since == 0L && !fired) { since = android.os.SystemClock.uptimeMillis(); performHapticFeedback(HapticFeedbackConstants.LONG_PRESS); invalidate() } }
    private fun cancel() { since = 0L; invalidate() }
    private fun fire() { if (fired) return; fired = true; since = 0L; performHapticFeedback(HapticFeedbackConstants.LONG_PRESS); onHeld?.invoke() }

    @SuppressLint("ClickableViewAccessibility") // screen readers are handled in performClick
    override fun onTouchEvent(e: MotionEvent): Boolean {
        when (e.actionMasked) {
            MotionEvent.ACTION_DOWN -> begin()
            MotionEvent.ACTION_MOVE -> if (e.x < 0 || e.y < 0 || e.x > width || e.y > height) cancel()
            MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> cancel()
        }
        return true
    }
    override fun onKeyDown(k: Int, e: KeyEvent) = if (k in CONFIRM) { begin(); true } else super.onKeyDown(k, e)
    override fun onKeyUp(k: Int, e: KeyEvent) = if (k in CONFIRM) { cancel(); true } else super.onKeyUp(k, e)

    /** TalkBack and switch users can't hold; for them a click on this second screen is the confirmation. */
    override fun performClick(): Boolean {
        super.performClick()
        if (context.getSystemService(AccessibilityManager::class.java).isEnabled) fire()
        return true
    }

    override fun onDraw(c: Canvas) {
        val part = if (since == 0L) 0f else ((android.os.SystemClock.uptimeMillis() - since) / HOLD_MS).coerceAtMost(1f)
        shape.reset(); shape.addRoundRect(0f, 0f, width.toFloat(), height.toFloat(), height / 2f, height / 2f, Path.Direction.CW)
        c.save(); c.clipPath(shape)
        fill.color = context.getColor(R.color.sos); c.drawRect(0f, 0f, width.toFloat(), height.toFloat(), fill)
        fill.color = 0xFF7A0F1D.toInt(); c.drawRect(0f, 0f, width * part, height.toFloat(), fill)
        c.restore()
        super.onDraw(c)
        if (part >= 1f) post(::fire) else if (since != 0L) postInvalidateOnAnimation()
    }
    private companion object {
        const val HOLD_MS = 2000f
        val CONFIRM = setOf(KeyEvent.KEYCODE_DPAD_CENTER, KeyEvent.KEYCODE_ENTER, KeyEvent.KEYCODE_SPACE, KeyEvent.KEYCODE_NUMPAD_ENTER)
    }
}
