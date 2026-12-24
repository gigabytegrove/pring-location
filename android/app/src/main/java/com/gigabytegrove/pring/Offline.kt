package com.gigabytegrove.pring

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Rect
import android.net.ConnectivityManager
import android.os.SystemClock
import android.util.Log
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.IOException

/** The phone's own copy of what the server last said: people, places, histories, photos. Lets the map open with no connection. */
class Mirror(c: Context) {
    private val dir = File(c.filesDir, "mirror")
    private var state: JSONObject? = null
    private var dirty = false

    private fun file(name: String) = File(dir.apply { mkdirs() }, name)
    fun write(f: File, bytes: ByteArray) {
        val tmp = File(f.path + ".tmp"); tmp.writeBytes(bytes)
        if (!tmp.renameTo(f)) { f.delete(); tmp.renameTo(f) }
    }

    @Synchronized fun state(): JSONObject? {
        if (state == null) state = try { JSONObject(file("state.json").readText()) } catch (_: IOException) { null } catch (_: JSONException) { null }
        return state
    }
    @Synchronized fun setState(s: JSONObject) {
        state = s; dirty = true; flush()
        // Someone this person may no longer see leaves the phone completely, history and photo included.
        val ids = HashSet<String>().apply { s.optJSONArray("people")?.each { add(it.getInt("id").toString()) } }
        redraw(); dir.listFiles()?.forEach { f -> Regex("^(?:last-|day-|photo-people|face-)(\\d+)").find(f.name)?.let { if (it.groupValues[1] !in ids) f.delete() } }
    }

    private var drawn = 0L
    private fun redraw(soon: Boolean = true) {
        val now = SystemClock.elapsedRealtime(); if (!soon && now - drawn < 20_000) return
        drawn = now; Engine.handler.post { Widget.redraw(Engine.ctx) }
    }
    @Synchronized fun face(id: Int): ByteArray? = file("face-$id").takeIf { it.isFile }?.readBytes()
    @Synchronized fun setFace(id: Int, png: ByteArray) { write(file("face-$id"), png); redraw() }

    /** Folds one live message into the copy. */
    @Synchronized fun apply(m: JSONObject) {
        val s = state() ?: return
        when (m.optString("type")) {
            "person" -> s.put("people", replace(s.getJSONArray("people"), m.getJSONObject("person"), "id"))
            "sos" -> { val a = m.getJSONObject("sos"); s.put("sos", replace(s.getJSONArray("sos"), a, "id", keep = a.isNull("ended"))) }
            else -> return
        }
        s.put("now", System.currentTimeMillis()); dirty = true; redraw(soon = false)
    }
    private fun replace(list: JSONArray, item: JSONObject, key: String, keep: Boolean = true): JSONArray {
        val out = JSONArray(); var done = false
        list.each { if (it.get(key).toString() == item.get(key).toString()) { done = true; if (keep) out.put(item) } else out.put(it) }
        if (!done && keep) out.put(item)
        return out
    }
    @Synchronized fun flush() {
        if (!dirty) return
        try { write(file("state.json"), state.toString().toByteArray()); dirty = false } catch (e: IOException) { Log.w("Pring", "Could not save the offline copy", e) }
    }

    @Synchronized fun save(key: String, body: JSONObject) {
        write(file(key), body.toString().toByteArray())
        // Chosen days pile up; the 40 most recent are plenty.
        dir.listFiles { f -> f.name.startsWith("day-") }?.sortedByDescending { it.lastModified() }?.drop(40)?.forEach { it.delete() }
    }
    @Synchronized fun load(key: String): Pair<JSONObject, Long>? = try { file(key).let { JSONObject(it.readText()) to it.lastModified() } } catch (_: IOException) { null } catch (_: JSONException) { null }

    fun photo(path: String, fetch: () -> ByteArray?): ByteArray? {
        val f = file("photo-" + path.filter { it.isLetterOrDigit() })
        if (f.isFile) return f.readBytes()
        return fetch()?.also { write(f, it) }
    }
    @Synchronized fun clear() { state = null; dirty = false; dir.deleteRecursively() }
}

/** Every map square that has been looked at stays on the phone, up to a size limit. */
class Tiles(c: Context) {
    private val dir = File(c.filesDir, "tiles")
    @Volatile private var failedAt = -RETRY

    /** The square itself, or an older copy, or a blown-up piece of a wider one. Null when the area was never seen. */
    fun get(z: Int, x: Int, y: Int, online: Boolean, layer: String = "", fetch: (String) -> Pair<ByteArray, Boolean>?): ByteArray? {
        val f = File(dir, "$layer$z/$x/$y")
        if (f.isFile && System.currentTimeMillis() - f.lastModified() < FRESH) return f.readBytes()
        if (online || SystemClock.elapsedRealtime() - failedAt > RETRY) {
            val (got, draft) = fetch("$layer$z/$x/$y") ?: (null to false)
            if (got != null) {
                if (draft) return got
                f.parentFile!!.mkdirs()
                val tmp = File(f.path + "." + Thread.currentThread().id)
                tmp.writeBytes(got); tmp.renameTo(f)
                return got
            }
            failedAt = SystemClock.elapsedRealtime()
        }
        return if (f.isFile) f.readBytes() else enlarge(z, x, y, layer)
    }

    private fun enlarge(z: Int, x: Int, y: Int, layer: String): ByteArray? {
        for (up in 1..minOf(5, z)) {
            val f = File(dir, "$layer${z - up}/${x shr up}/${y shr up}")
            if (!f.isFile) continue
            val src = BitmapFactory.decodeFile(f.path) ?: continue
            val n = src.width shr up
            if (n < 4) return null
            val left = (x and ((1 shl up) - 1)) * n; val top = (y and ((1 shl up) - 1)) * n
            val out = Bitmap.createBitmap(256, 256, Bitmap.Config.ARGB_8888)
            android.graphics.Canvas(out).drawBitmap(src, Rect(left, top, left + n, top + n), Rect(0, 0, 256, 256), android.graphics.Paint(android.graphics.Paint.FILTER_BITMAP_FLAG))
            return ByteArrayOutputStream().also { out.compress(Bitmap.CompressFormat.PNG, 100, it) }.toByteArray()
        }
        return null
    }

    fun trim() {
        val files = dir.walkTopDown().filter { it.isFile }.toList()
        var size = files.sumOf { it.length() }
        for (f in files.sortedBy { it.lastModified() }) { if (size <= LIMIT) break; size -= f.length(); f.delete() }
    }
    fun clear() { dir.deleteRecursively() }
    fun size() = dir.walkTopDown().filter { it.isFile }.sumOf { it.length() }

    private companion object { const val FRESH = 30L * 86_400_000; const val RETRY = 15_000L; const val LIMIT = 300L * 1024 * 1024 }
}

/** Answers the interface's requests: from the server when it can be reached, otherwise from this phone. */
class Bridge(private val store: Store, private val mirror: Mirror, private val queue: Queue) {
    @Volatile var online = false
    /** Admin rights for the settings pages, given for half an hour against the password. Only ever in memory. */
    @Volatile var admin: String? = null
    private val token get() = admin ?: store.token
    private val history = Regex("people/(\\d+)/history\\?start=(\\d+)&end=(\\d+)")

    fun handle(q: JSONObject): JSONObject {
        val path = q.getString("path"); val method = q.optString("method", "GET")
        val out = JSONObject().put("id", q.getInt("id"))
        try {
            when {
                path == "me" -> out.put("data", JSONObject().put("id", store.personId).put("name", store.person).put("kind", "app").put("admin", false))
                // Opens at once from the phone; the live connection brings the current state a moment later.
                path == "state" -> mirror.state().let { s ->
                    if (s != null) out.put("data", s).put("saved", s.optLong("now", 1)) else out.put("data", get(path).also(mirror::setState))
                }
                method == "GET" && history.matches(path) -> history(path, out)
                // The last ones stay readable without a connection.
                method == "GET" && (path == "messages" || path == "activity") -> try { out.put("data", any(path).also { mirror.save(path, JSONObject().put("list", it)) }) }
                    catch (e: IOException) { if (e is HttpError) throw e; out.put("data", mirror.load(path)?.first?.getJSONArray("list") ?: throw e) }
                method == "GET" -> out.put("data", any(path))
                else -> out.put("data", Net.send(store.server!!, token, method, path, q.optJSONObject("body")))
            }
        } catch (e: HttpError) {
            if (e.code == 401 && admin != null) { admin = null; return out.put("locked", true).put("error", "The settings locked themselves again. Unlock them to continue.") }
            if (e.code == 401) Engine.handler.post { Engine.upload() }
            out.put("error", e.message)
        } catch (_: IOException) {
            out.put("error", "Can't reach the server. Check your connection and try again.")
        }
        return out
    }
    private fun get(path: String) = JSONObject(Net.get(store.server ?: throw IOException(), store.token, path).decodeToString())
    private fun any(path: String): Any = Net.get(store.server ?: throw IOException(), token, path).decodeToString().let { if (it.startsWith("[")) JSONArray(it) else JSONObject(it) }

    private fun history(path: String, out: JSONObject) {
        val (uid, start, end) = history.matchEntire(path)!!.destructured
        val rolling = end.toLong() > System.currentTimeMillis() - 120_000 && end.toLong() - start.toLong() == 86_400_000L
        val key = if (rolling) "last-$uid" else "day-$uid-$start"
        val saved = if (online) null else mirror.load(key)
        if (saved != null) { out.put("data", withOwn(saved.first, uid.toInt(), end.toLong())).put("saved", saved.second); return }
        try { out.put("data", withOwn(get(path).also { mirror.save(key, it) }, uid.toInt(), end.toLong())) }
        catch (e: IOException) {
            if (e is HttpError) throw e
            val s = mirror.load(key) ?: throw HttpError(0, "This day isn't saved on the phone. It opens again when the server can be reached.")
            out.put("data", withOwn(s.first, uid.toInt(), end.toLong())).put("saved", s.second)
        }
    }

    /** My own movements since the connection dropped are on this phone, so they belong on the map too. */
    private fun withOwn(h: JSONObject, uid: Int, end: Long): JSONObject {
        if (uid != store.personId) return h
        val points = h.getJSONArray("points")
        val last = if (points.length() > 0) points.getJSONArray(points.length() - 1).getLong(0) else 0
        for (p in queue.since(last, end)) points.put(JSONArray().put(p.getLong("ts")).put(p.getDouble("lat")).put(p.getDouble("lon")).put(p.optInt("acc")).put(p.opt("speed") ?: JSONObject.NULL))
        return h
    }

    /** Me, by this phone's own GPS, for when the server can't say. */
    fun me(fix: android.location.Location?): JSONObject? {
        fix ?: return null
        var me: JSONObject? = null
        mirror.state()?.getJSONArray("people")?.each { if (it.getInt("id") == store.personId) me = JSONObject(it.toString()) }
        return me?.put("local", true)?.put("last_seen", fix.time)?.put("fix", JSONObject().put("ts", fix.time).put("lat", fix.latitude).put("lon", fix.longitude)
            .put("acc", fix.accuracy.toDouble()).put("speed", if (fix.hasSpeed()) fix.speed.toDouble() else JSONObject.NULL).put("bearing", if (fix.hasBearing()) fix.bearing.toDouble() else JSONObject.NULL))
    }

    /** Keeps the copy current in the background: positions often, everyone's past day hourly and only on free networks. */
    fun refresh(c: Context, daysToo: Boolean) {
        val s = try { get("state") } catch (_: IOException) { return }
        mirror.setState(s)
        s.getJSONArray("people").each { p ->
            val a = p.optString("avatar")
            if (a.startsWith("photo-")) photo("people/${p.getInt("id")}/photo/${a.removePrefix("photo-")}")
        }
        if (!daysToo || c.getSystemService(ConnectivityManager::class.java).isActiveNetworkMetered) return
        val now = System.currentTimeMillis()
        s.getJSONArray("people").each { p ->
            val id = p.getInt("id")
            try { mirror.save("last-$id", get("people/$id/history?start=${now - 86_400_000}&end=$now")) } catch (_: IOException) { return@each }
        }
    }
    fun photo(path: String): ByteArray? = mirror.photo(path) { try { Net.get(store.server!!, store.token, path) } catch (_: IOException) { null } }
    /** layer: "" for streets, "photo/" or "hybrid/". */
    fun tile(tiles: Tiles, z: Int, x: Int, y: Int, layer: String = ""): ByteArray? = tiles.get(z, x, y, online, layer) { p ->
        try { Net.tile(store.server!!, store.token, "/tiles/$p.png") } catch (_: IOException) { null }
    }
}
