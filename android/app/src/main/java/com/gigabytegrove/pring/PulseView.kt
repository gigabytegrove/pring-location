package com.gigabytegrove.pring

import android.animation.ValueAnimator
import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.util.AttributeSet
import android.view.View
import android.view.animation.LinearInterpolator
import androidx.appcompat.content.res.AppCompatResources

/** Rings spreading from a warning sign. Holds still when the phone has animations turned off. */
class PulseView(c: Context, a: AttributeSet?) : View(c, a) {
    private val white = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.WHITE }
    private val ring = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.WHITE; style = Paint.Style.STROKE; strokeWidth = 4 * resources.displayMetrics.density }
    private val sign = AppCompatResources.getDrawable(c, R.drawable.ic_help)!!.mutate().apply { setTint(c.getColor(R.color.sos)) }
    private var t = 0.35f
    private val run = ValueAnimator.ofFloat(0f, 1f).apply {
        duration = 2200; repeatCount = ValueAnimator.INFINITE; interpolator = LinearInterpolator()
        addUpdateListener { t = it.animatedValue as Float; invalidate() }
    }
    override fun onAttachedToWindow() { super.onAttachedToWindow(); if (ValueAnimator.areAnimatorsEnabled()) run.start() }
    override fun onDetachedFromWindow() { run.cancel(); super.onDetachedFromWindow() }

    override fun onDraw(c: Canvas) {
        val x = width / 2f; val y = height / 2f; val max = minOf(x, y) - ring.strokeWidth; val core = max * .48f
        for (k in 0..1) { val p = (t + k * .5f) % 1f; ring.alpha = ((1 - p) * 200).toInt(); c.drawCircle(x, y, core + (max - core) * p, ring) }
        c.drawCircle(x, y, core, white)
        val h = (core * .62f).toInt(); val dy = (core * .08f).toInt()
        sign.setBounds(x.toInt() - h, y.toInt() - h - dy, x.toInt() + h, y.toInt() + h - dy); sign.draw(c)
    }
}
