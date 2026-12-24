package com.gigabytegrove.pring

import android.content.Intent
import android.net.Uri
import android.text.format.DateUtils
import org.json.JSONObject
import java.util.Locale

/**
 * Opens the phone's own messaging app with a call for help filled in, for when the server can't be reached.
 * The person presses Send there, so Pring needs no permission to text.
 */
object Texting {
    fun contacts(): List<JSONObject> = ArrayList<JSONObject>().apply { Engine.store.contacts.each { add(it) } }

    fun body(): String {
        val c = Engine.ctx; val s = Engine.store
        val head = c.getString(if (s.sosReason == "crash") R.string.sms_crash else R.string.sms_help, s.person)
        val l = Engine.lastFix ?: return head + " " + c.getString(R.string.sms_nowhere)
        return head + " " + c.getString(R.string.sms_where, DateUtils.formatDateTime(c, l.time, DateUtils.FORMAT_SHOW_TIME),
            String.format(Locale.US, "https://maps.google.com/?q=%.5f,%.5f", l.latitude, l.longitude))
    }

    fun compose() = Intent(Intent.ACTION_SENDTO, Uri.fromParts("smsto", contacts().joinToString(";") { c -> c.getString("number").filter { it.isDigit() || it == '+' } }, null)).putExtra("sms_body", body())
}
