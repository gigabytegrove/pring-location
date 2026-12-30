package com.gigabytegrove.pring

import android.app.Activity
import android.content.Intent
import android.os.Bundle
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.core.content.IntentCompat

/** Explains the system confirmation without impersonating Android's installer. */
class UpdateGuideActivity : Activity() {
    companion object {
        fun guide(c: android.content.Context, confirmation: Intent) =
            Intent(c, UpdateGuideActivity::class.java).putExtra("confirmation", confirmation)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    }
    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        val confirmation = IntentCompat.getParcelableExtra(intent, "confirmation", Intent::class.java)
        val density = resources.displayMetrics.density
        fun dp(n: Int) = (n * density + .5f).toInt()
        val column = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(24), dp(32), dp(24), dp(24))
        }
        fun label(value: String, size: Float) {
            column.addView(TextView(this).apply {
                text = value; textSize = size
                setPadding(0, 0, 0, dp(16))
            })
        }
        label("Pring needs an update", 26f)
        label("1.12 LTS · New build", 16f)
        label("This update comes from your Pring server. Pring is distributed independently of Google Play, so Android may ask you to approve installation.", 17f)
        label("The APK signing certificate was checked before installation.", 16f)
        label("What you may see next (illustration)", 18f)
        val example = TextView(this).apply {
            text = "Pring\n\nDo you want to update this app?\n\nCancel                 Update"
            textSize = 18f
            setPadding(dp(16), dp(16), dp(16), dp(16))
            setBackgroundColor(0xffeeeeee.toInt())
            setTextColor(0xff202020.toInt())
        }
        column.addView(example)
        label("1. Tap Continue below.\n2. On Android's own screen, tap Update or Install.\n3. If your phone is managed and installation is blocked, ask your parent or administrator.", 17f)
        column.addView(Button(this).apply {
            text = "Continue to Android installer"
            isEnabled = confirmation != null
            setOnClickListener {
                try { startActivity(confirmation ?: return@setOnClickListener); finish() }
                catch (_: android.content.ActivityNotFoundException) {
                    android.widget.Toast.makeText(this@UpdateGuideActivity, "Open Pring and request the update again.", android.widget.Toast.LENGTH_LONG).show()
                    finish()
                }
            }
        })
        column.addView(Button(this).apply {
            text = "Remind me later"
            setOnClickListener { if (confirmation != null) Notify.update(confirmation); finish() }
        })
        setContentView(ScrollView(this).apply { addView(column) })
    }
}
