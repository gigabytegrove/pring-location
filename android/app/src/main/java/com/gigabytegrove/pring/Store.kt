package com.gigabytegrove.pring

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import androidx.core.content.edit
import org.json.JSONArray
import org.json.JSONObject

/** What this phone remembers: its connection, the server's settings, and a call for help in progress. */
class Store(ctx: Context) {
    private val p = ctx.getSharedPreferences("pring", Context.MODE_PRIVATE)
    private fun str(k: String) = p.getString(k, null)
    private fun put(k: String, v: String?) = p.edit(commit = true) { putString(k, v) }

    var server get() = str("server"); set(v) = put("server", v)
    var token get() = str("token"); set(v) = put("token", v)
    var person get() = str("person"); set(v) = put("person", v)
    var personId get() = p.getInt("person_id", 0); set(v) = p.edit { putInt("person_id", v) }
    var config: JSONObject
        get() = JSONObject(str("config") ?: "{}")
        set(v) = put("config", v.toString())

    /** My own call for help. Saved to disk so it survives the app being killed before it is delivered. */
    var sosId get() = str("sos"); set(v) = put("sos", v)
    var sosSent get() = p.getBoolean("sos_sent", false); set(v) = p.edit(commit = true) { putBoolean("sos_sent", v) }
    var sosEnding get() = p.getBoolean("sos_ending", false); set(v) = p.edit(commit = true) { putBoolean("sos_ending", v) }

    var updateCode get() = p.getInt("up_code", 0); set(v) = p.edit { putInt("up_code", v) }
    /** Screens newer than the app: which build they came from, its fingerprint, and whether they opened fine here. */
    var uiCode get() = p.getInt("ui_code", 0); set(v) = p.edit(commit = true) { putInt("ui_code", v) }
    var uiMade: String get() = p.getString("ui_made", null).orEmpty(); set(v) = p.edit(commit = true) { putString("ui_made", v) }
    var uiGood get() = p.getInt("ui_good", 0); set(v) = p.edit { putInt("ui_good", v) }
    var uiBad get() = p.getInt("ui_bad", 0); set(v) = p.edit { putInt("ui_bad", v) }
    var updateTried get() = p.getLong("up_tried", 0); set(v) = p.edit { putLong("up_tried", v) }
    /** The server's request to update now that was handled last, and how the last try ended: "confirm" or "failed:why". */
    var updateAsk get() = p.getLong("up_ask", 0); set(v) = p.edit { putLong("up_ask", v) }
    var updateEnd: String get() = p.getString("up_end", null).orEmpty(); set(v) = p.edit { putString("up_end", v) }
    var updateTries get() = p.getInt("up_tries", 0); set(v) = p.edit { putInt("up_tries", v) }

    var sosReason get() = str("sos_reason") ?: "help"; set(v) = put("sos_reason", v)
    var sosAt get() = p.getLong("sos_at", 0); set(v) = p.edit { putLong("sos_at", v) }

    /** Who to text, as the server last said. Kept here because the point is to work without it. */
    var contacts: JSONArray get() = JSONArray(str("contacts") ?: "[]"); set(v) = put("contacts", v.toString())
    var crash get() = p.getBoolean("crash", true); set(v) = p.edit { putBoolean("crash", v) }
    var nav get() = p.getBoolean("nav", false); set(v) = p.edit { putBoolean("nav", v) }
    var hideNote get() = p.getBoolean("hide_note", true); set(v) = p.edit { putBoolean("hide_note", v) }

    /** Other people's calls for help that someone already silenced on this phone. */
    var silenced: Set<String>
        get() = p.getStringSet("silenced", emptySet())!!.toSet()
        set(v) = p.edit { putStringSet("silenced", v) }

    val paired get() = server != null && token != null
    fun seconds(key: String, default: Int) = config.optInt(key, default).coerceIn(5, 86400) * 1000L
    /** Leaving a server. The screens and sounds belong to the phone, not to the server, so they stay. */
    fun clear() {
        val keep = listOf(uiCode, uiGood, uiBad); val made = uiMade; val sounds = p.all.filterKeys { it.startsWith("tone_") || it.startsWith("chan_") }
        p.edit(commit = true) { clear(); sounds.forEach { (k, v) -> if (v is Int) putInt(k, v) else putString(k, v as String) } }
        uiMade = made; uiCode = keep[0]; uiGood = keep[1]; uiBad = keep[2]
    }

    /** The sound chosen for one kind of alert, and how many times it was changed. See Tones.kt. */
    fun tone(kind: String) = str("tone_$kind")
    fun setTone(kind: String, tone: String) = put("tone_$kind", tone)
    fun channel(kind: String) = p.getInt("chan_$kind", 1)
    fun setChannel(kind: String, n: Int) = p.edit(commit = true) { putInt("chan_$kind", n) }
}

/** Fixes waiting to be uploaded. Nothing is dropped while the phone is offline (up to about a month at 15 s). */
class Queue(ctx: Context) : SQLiteOpenHelper(ctx, "queue.db", null, 2) {
    override fun onCreate(db: SQLiteDatabase) = db.execSQL("CREATE TABLE q(ts INTEGER PRIMARY KEY, json TEXT NOT NULL)").also { onUpgrade(db, 1, 2) }
    override fun onUpgrade(db: SQLiteDatabase, a: Int, b: Int) = db.execSQL("CREATE TABLE drive(id INTEGER PRIMARY KEY, json TEXT NOT NULL)")

    fun addDrive(json: JSONObject) { writableDatabase.insert("drive", null, ContentValues().apply { put("json", json.toString()) }) }
    fun drive(): Pair<JSONArray, Long> = readableDatabase.rawQuery("SELECT id,json FROM drive ORDER BY id LIMIT 200", null).use {
        val out = JSONArray(); var last = 0L
        while (it.moveToNext()) { last = it.getLong(0); out.put(JSONObject(it.getString(1))) }
        out to last
    }
    fun removeDrive(last: Long) { writableDatabase.delete("drive", "id <= ?", arrayOf(last.toString())) }

    fun add(ts: Long, json: JSONObject) {
        writableDatabase.insertWithOnConflict("q", null, ContentValues().apply { put("ts", ts); put("json", json.toString()) },
            SQLiteDatabase.CONFLICT_IGNORE)
        writableDatabase.execSQL("DELETE FROM q WHERE ts <= (SELECT ts FROM q ORDER BY ts DESC LIMIT 1 OFFSET $MAX)")
    }

    /** Oldest first, with the timestamp of the last one so exactly this batch can be removed after upload. */
    fun batch(): Pair<JSONArray, Long> = readableDatabase.rawQuery("SELECT ts,json FROM q ORDER BY ts LIMIT 500", null).use {
        val out = JSONArray(); var last = 0L
        while (it.moveToNext()) { last = it.getLong(0); out.put(JSONObject(it.getString(1))) }
        out to last
    }

    fun since(ts: Long, until: Long): List<JSONObject> = readableDatabase.rawQuery("SELECT json FROM q WHERE ts > ? AND ts <= ? ORDER BY ts", arrayOf(ts.toString(), until.toString())).use {
        buildList { while (it.moveToNext()) add(JSONObject(it.getString(0))) }
    }

    fun removeThrough(ts: Long) { writableDatabase.delete("q", "ts <= ?", arrayOf(ts.toString())) }
    fun size() = android.database.DatabaseUtils.queryNumEntries(readableDatabase, "q")
    fun clear() { writableDatabase.delete("q", null, null); writableDatabase.delete("drive", null, null) }

    private companion object { const val MAX = 180_000 }
}
