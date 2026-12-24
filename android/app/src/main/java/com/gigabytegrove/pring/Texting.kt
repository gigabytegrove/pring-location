package com.gigabytegrove.pring

import android.Manifest
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.telephony.SmsManager
import android.text.format.DateUtils
import android.util.Log
import androidx.core.content.ContextCompat
import org.json.JSONObject
import java.util.Locale

/** Texts the family when a call for help can't get through the server. Texts work on a phone signal alone, without data. */
object Texting {
    private val main = Handler(Looper.getMainLooper())
    private const val FIRST = 20_000L
    private const val NOBODY = 90_000L

    fun allowed(c: Context) = ContextCompat.checkSelfPermission(c, Manifest.permission.SEND_SMS) == PackageManager.PERMISSION_GRANTED
    fun on(c: Context) = Engine.store.sms && allowed(c)
    fun contacts(): List<JSONObject> = ArrayList<JSONObject>().apply { Engine.store.contacts.each { add(it) } }

    fun arm() { for (t in longArrayOf(FIRST, FIRST + 1000, 45_000, NOBODY + 1000, 150_000)) main.postDelayed(::check, t) }

    /** The server never answered, or it did but no phone picked it up. */
    fun due(now: Long): Boolean {
        val s = Engine.store
        if (s.sosId == null || s.sosEnding || s.sosTexted || s.sosTries >= 5) return false
        val waited = now - s.sosAt
        if (!s.sosSent) return waited >= FIRST
        var reached = false
        Engine.mySos?.getJSONArray("people")?.each { if (!it.isNull("delivered")) reached = true }
        return !reached && waited >= NOBODY
    }

    fun check() {
        if (!due(System.currentTimeMillis()) || !on(Engine.ctx) || contacts().isEmpty()) return
        Engine.store.sosTexted = true; Engine.store.sosTries++
        send(body())
    }
    fun safe() { if (Engine.store.sosTexted && on(Engine.ctx)) send(Engine.ctx.getString(R.string.sms_safe, Engine.store.person)) }

    fun body(): String {
        val c = Engine.ctx; val s = Engine.store
        val head = c.getString(if (s.sosReason == "crash") R.string.sms_crash else R.string.sms_help, s.person)
        val l = Engine.lastFix ?: return head + " " + c.getString(R.string.sms_nowhere)
        return head + " " + c.getString(R.string.sms_where, DateUtils.formatDateTime(c, l.time, DateUtils.FORMAT_SHOW_TIME),
            String.format(Locale.US, "https://maps.google.com/?q=%.5f,%.5f", l.latitude, l.longitude))
    }

    private fun send(text: String) = contacts().forEachIndexed { n, who ->
        try { sender(n, who.getString("name"), who.getString("number").filter { it.isDigit() || it == '+' }, text) }
        catch (e: Exception) { Log.e("Pring", "Could not text", e); Engine.texted(who.getString("name"), false) } // a tablet without a phone, say
    }

    @androidx.annotation.VisibleForTesting
    var sender: (Int, String, String, String) -> Unit = { n, name, number, text ->
        val c = Engine.ctx
        @Suppress("DEPRECATION") val sm = if (Build.VERSION.SDK_INT >= 31) c.getSystemService(SmsManager::class.java) else SmsManager.getDefault()
        val parts = sm.divideMessage(text)
        val done = PendingIntent.getBroadcast(c, 100 + n, Intent(c, TextResult::class.java).putExtra("name", name), PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        sm.sendMultipartTextMessage(number, null, parts, ArrayList(List(parts.size) { done }), null)
    }

    /** Opens the messaging app with everything filled in, for when Android won't let us send by ourselves. */
    fun compose() = Intent(Intent.ACTION_SENDTO, Uri.fromParts("smsto", contacts().joinToString(";") { it.getString("number") }, null)).putExtra("sms_body", body())
}

class TextResult : BroadcastReceiver() {
    override fun onReceive(c: Context, i: Intent) = Engine.texted(i.getStringExtra("name").orEmpty(), resultCode == android.app.Activity.RESULT_OK)
}
