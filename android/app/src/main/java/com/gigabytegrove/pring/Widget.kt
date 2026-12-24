package com.gigabytegrove.pring

import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.os.Bundle
import android.text.format.DateUtils
import android.widget.RemoteViews
import org.json.JSONObject

/** Everyone at a glance on the home screen, from the phone's own copy of the last known state. */
class Widget : AppWidgetProvider() {
    override fun onUpdate(c: Context, m: AppWidgetManager, ids: IntArray) = ids.forEach { draw(c, m, it) }
    override fun onAppWidgetOptionsChanged(c: Context, m: AppWidgetManager, id: Int, o: Bundle) = draw(c, m, id)

    companion object {
        private fun ids(c: Context) = AppWidgetManager.getInstance(c)?.getAppWidgetIds(ComponentName(c, Widget::class.java)) ?: IntArray(0)
        fun used(c: Context) = ids(c).isNotEmpty()
        fun redraw(c: Context) { val m = AppWidgetManager.getInstance(c) ?: return; ids(c).forEach { draw(c, m, it) } }

        private fun open(c: Context, code: Int, person: Int?) = PendingIntent.getActivity(c, code, Intent(c, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            .setAction("widget:$code").apply { person?.let { putExtra("person", it) } }, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)

        private fun draw(c: Context, m: AppWidgetManager, id: Int) {
            val state = if (Engine.store.paired) Engine.mirror.state() else null
            val v = RemoteViews(c.packageName, R.layout.widget)
            v.removeAllViews(R.id.rows); v.setOnClickPendingIntent(R.id.widget, open(c, 9000, null))
            val people = ArrayList<JSONObject>().apply { state?.optJSONArray("people")?.each { add(it) } }.sortedBy { it.getInt("id") == Engine.store.personId }
            v.setTextViewText(R.id.when_, state?.optLong("now")?.takeIf { it > 0 }?.let { c.getString(R.string.as_of, time(c, it)) } ?: c.getString(R.string.widget_empty))
            // Launchers give the height in portrait as the maximum; each row is 50 dp and the heading 34.
            val room = (((m.getAppWidgetOptions(id).getInt(AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT, 160)) - 34) / 50).coerceIn(1, 12)
            people.take(room).forEach { p ->
                val row = RemoteViews(c.packageName, R.layout.widget_row); val pid = p.getInt("id")
                row.setImageViewBitmap(R.id.face, face(p)); row.setTextViewText(R.id.name, p.getString("name")); row.setTextViewText(R.id.where, where(c, p))
                row.setOnClickPendingIntent(R.id.row, open(c, 9001 + pid, pid)); v.addView(R.id.rows, row)
            }
            m.updateAppWidget(id, v)
        }

        private fun time(c: Context, ts: Long) = DateUtils.formatDateTime(c, ts, DateUtils.FORMAT_SHOW_TIME)
        private fun since(c: Context, ts: Long) = if (System.currentTimeMillis() - ts < 20 * 3_600_000) time(c, ts) else DateUtils.formatDateTime(c, ts, DateUtils.FORMAT_SHOW_WEEKDAY or DateUtils.FORMAT_ABBREV_WEEKDAY or DateUtils.FORMAT_SHOW_TIME)

        /** Says "since", not "for", because the text stays the same until the next update. */
        fun where(c: Context, p: JSONObject): String {
            val seen = p.optLong("last_seen"); val spot = p.optJSONObject("spot"); val trip = p.optJSONObject("trip")
            if (!p.optBoolean("paired") && p.isNull("fix")) return c.getString(R.string.w_no_phone)
            if (p.optString("gps") == "off" || p.optString("gps") == "no_permission") return c.getString(R.string.w_off)
            if (System.currentTimeMillis() - seen > Engine.store.config.optLong("offline_after_s", 300) * 1000 + 300_000) return c.getString(R.string.w_silent, if (seen > 0) since(c, seen) else "?")
            if (trip != null) {
                val to = trip.optString("name"); val eta = trip.optLong("eta")
                return if (eta > 0) (if (to.isEmpty()) c.getString(R.string.w_trip_eta, time(c, eta)) else c.getString(R.string.w_trip_to_eta, to, time(c, eta))) else if (to.isEmpty()) c.getString(R.string.w_trip) else c.getString(R.string.w_trip_to, to)
            }
            return when (spot?.optString("kind")) {
                "place" -> c.getString(R.string.w_place, spot.getString("name"), since(c, spot.getLong("since")))
                "stop" -> c.getString(R.string.w_stop, since(c, spot.getLong("since"))); null -> c.getString(R.string.w_away); else -> c.getString(R.string.w_moving)
            }
        }

        private fun face(p: JSONObject): Bitmap {
            Engine.mirror.face(p.getInt("id"))?.let { b -> BitmapFactory.decodeByteArray(b, 0, b.size)?.let { return it } }
            val n = 128; val out = Bitmap.createBitmap(n, n, Bitmap.Config.ARGB_8888); val g = Canvas(out); val paint = Paint(Paint.ANTI_ALIAS_FLAG)
            paint.color = try { Color.parseColor(p.optString("color")) } catch (_: IllegalArgumentException) { Color.GRAY }
            g.drawCircle(n / 2f, n / 2f, n / 2f, paint)
            paint.color = Color.WHITE; paint.textSize = 60f; paint.textAlign = Paint.Align.CENTER; paint.isFakeBoldText = true
            g.drawText(p.optString("name", "?").take(1).uppercase(), n / 2f, n / 2f - (paint.ascent() + paint.descent()) / 2, paint)
            return out
        }
    }
}
