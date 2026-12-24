package com.gigabytegrove.pring

import android.os.Build
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONException
import org.json.JSONObject
import java.io.IOException
import java.util.concurrent.TimeUnit

class HttpError(val code: Int, message: String) : IOException(message)

object Net {
    val VERSION get() = Ui.version
    val http: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(10, TimeUnit.SECONDS).readTimeout(20, TimeUnit.SECONDS).writeTimeout(20, TimeUnit.SECONDS)
        .callTimeout(40, TimeUnit.SECONDS).pingInterval(30, TimeUnit.SECONDS)
        // A redirect could carry the token or a location to another host, or down to plain http.
        .followRedirects(false).build()

    /** For the connection that is always open. TrackerService keeps it alive together with the uploads. */
    private val steady by lazy { http.newBuilder().pingInterval(0, TimeUnit.SECONDS).build() }

    /** Accepts https anywhere, and http only where traffic stays on a private network or VPN. */
    fun cleanServer(input: String): String? {
        var s = input.trim().trimEnd('/')
        if (s.isEmpty()) return null
        if ("://" !in s) s = (if (isPrivate(s.substringBefore('/').substringBeforeLast(':'))) "http://" else "https://") + s
        val u: HttpUrl = s.toHttpUrlOrNull() ?: return null
        if (!u.isHttps && !isPrivate(u.host)) return null
        return u.newBuilder().encodedPath("/").query(null).fragment(null).build().toString().trimEnd('/')
    }

    fun isPrivate(host: String): Boolean {
        val h = host.lowercase().trim('[', ']')
        if (h == "localhost" || h.endsWith(".local") || h.endsWith(".lan") || h.endsWith(".home.arpa") || h.endsWith(".internal") || h.endsWith(".ts.net")) return true
        if (h.contains(':')) return h == "::1" || h.startsWith("fd") || h.startsWith("fc") || h.startsWith("fe80")
        val o = h.split('.').map { it.toIntOrNull() ?: return !h.contains('.') }
        if (o.size != 4) return !h.contains('.')
        return o[0] == 10 || o[0] == 127 || (o[0] == 192 && o[1] == 168) || (o[0] == 172 && o[1] in 16..31) ||
            (o[0] == 100 && o[1] in 64..127) || (o[0] == 169 && o[1] == 254)
    }

    private fun request(server: String, token: String?, path: String) = Request.Builder().url(if (path.startsWith("/")) server + path else "$server/api/$path")
        .apply { token?.let { header("Authorization", "Bearer $it") } }

    /** Blocking; never call on the main thread. */
    fun post(server: String, token: String?, path: String, body: JSONObject = JSONObject()) = send(server, token, "POST", path, body)

    /** Blocking read of anything the server serves. */
    fun get(server: String, token: String?, path: String): ByteArray = http.newCall(request(server, token, path).build()).execute().use { r ->
        if (!r.isSuccessful) throw HttpError(r.code, detail(r.body?.string()) ?: "The server answered with an error (${r.code})")
        r.body!!.bytes()
    }
    /** A map square, and whether it is only a stand-in until the server has the sharp one. */
    fun tile(server: String, token: String?, path: String): Pair<ByteArray, Boolean> = http.newCall(request(server, token, path).build()).execute().use { r ->
        if (!r.isSuccessful) throw HttpError(r.code, "No map square (${r.code})")
        r.body!!.bytes() to (r.header("X-Tile") == "draft")
    }
    private fun detail(text: String?) = try { JSONObject(text.orEmpty()).let { j -> j.optJSONArray("detail")?.optJSONObject(0)?.optString("msg") ?: j.optString("detail") }.takeIf { it.isNotEmpty() } } catch (_: JSONException) { null }

    fun send(server: String, token: String?, method: String, path: String, body: JSONObject?): JSONObject {
        val req = request(server, token, path).method(method, (body ?: JSONObject()).toString().toRequestBody("application/json".toMediaType())).build()
        http.newCall(req).execute().use { r ->
            val text = r.body?.string().orEmpty()
            val json = try { JSONObject(text) } catch (_: JSONException) { null }
            if (!r.isSuccessful) throw HttpError(r.code, detail(text) ?: "The server answered with an error (${r.code})")
            return json ?: throw IOException("That address isn't a Pring server")
        }
    }

    /** Null when this address leads to the same server and still knows this phone; otherwise what is wrong with it. */
    fun problem(c: android.content.Context, server: String, token: String?, person: Int): String? = try {
        if (JSONObject(get(server, token, "me").decodeToString()).optInt("id") == person) null else c.getString(R.string.other_server, server)
    } catch (e: HttpError) { c.getString(if (e.code == 401) R.string.other_server else R.string.not_pring, server) }
    catch (_: IOException) { c.getString(R.string.no_server_at, server) } catch (_: JSONException) { c.getString(R.string.not_pring, server) }

    fun cancelUploads() = http.dispatcher.runningCalls().filter { it.request().url.encodedPath.endsWith("/points") }.forEach { it.cancel() }

    fun pair(server: String, code: String) = post(server, null, "pair", JSONObject()
        .put("code", code).put("kind", "device").put("label", "${Build.MANUFACTURER} ${Build.MODEL}".take(80)).put("app_version", VERSION).put("package", BuildConfig.APPLICATION_ID))

    fun socket(server: String, token: String, l: WebSocketListener, view: Boolean = false): WebSocket = (if (view) http else steady).newWebSocket(request(server, token, if (view) "ws?view=1" else "ws").build(), l)
}
