package com.gigabytegrove.pring

import android.app.NotificationManager
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Canvas
import android.location.Location
import android.net.Uri
import android.os.Looper
import android.view.View
import androidx.test.core.app.ApplicationProvider
import com.gigabytegrove.pring.databinding.DialogHelpBinding
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File
import java.util.concurrent.CopyOnWriteArrayList

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w390dp-h844dp-xhdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class PringTest {
    private val web = MockWebServer()
    private val seen = CopyOnWriteArrayList<Pair<String, JSONObject>>()
    @Volatile private var online = true
    @Volatile private var active = JSONArray()
    @Volatile private var apk: ByteArray? = null
    @Volatile private var onOffer: JSONObject? = null
    private val app: App = ApplicationProvider.getApplicationContext()

    private fun config() = JSONObject("""{"ping_interval_s":15,"stationary_interval_s":60,"stationary_after_s":300,"sos_interval_s":5,"emergency_number":"911"}""")
    private fun alert(id: String, uid: Int, name: String) = JSONObject("""{"id":"$id","user_id":$uid,"name":"$name","started":1,"ended":null,"lat":40.0,"lon":-75.0,
        "people":[{"user_id":1,"name":"Alex","delivered":5,"responding":null},{"user_id":3,"name":"Dana","delivered":5,"responding":6}]}""")
    private fun syncBody() = JSONObject().put("config", config()).put("pings", JSONArray()).put("sos", active).apply { onOffer?.let { put("app", it) } }

    @Before fun setUp() {
        web.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                if (!online) return MockResponse().setResponseCode(503)
                if (request.path!!.startsWith("/download/")) return MockResponse().setBody(okio.Buffer().write(apk ?: "new build".toByteArray()))
                if (request.path == "/api/state") return MockResponse().setResponseCode(503) // the offline copy refreshes on its own thread
                val path = request.path!!; val body = request.body.readUtf8().let { if (it.startsWith("{")) JSONObject(it) else JSONObject() }
                seen += path to body
                val r = when {
                    path == "/api/me" -> JSONObject().put("id", 2)
                    path == "/api/points" -> syncBody()
                    path == "/api/sos" -> alert(body.getString("id"), 2, "Sam")
                    path.endsWith("/reply") -> alert(path.split('/')[3], 9, "Lee")
                    path.endsWith("/end") -> alert(path.split('/')[3], 2, "Sam").put("ended", 9)
                    else -> JSONObject()
                }
                return MockResponse().setBody(r.toString())
            }
        }
        web.start()
        Engine.forget()
        Engine.store.apply { server = web.url("/").toString().trimEnd('/'); token = "t"; person = "Sam"; personId = 2; config = config() }
    }
    @After fun tearDown() { online = true; Engine.forget(); settle(); web.shutdown() }

    private fun settle(ms: Long = 0) {
        val l = shadowOf(Engine.handler.looper)
        if (ms > 0) l.idleFor(java.time.Duration.ofMillis(ms)) else l.idle()
        shadowOf(Looper.getMainLooper()).idle()
    }
    private fun fix(t: Long, lat: Double) = Location("gps").apply { time = t; latitude = lat; longitude = -75.0; accuracy = 5f; elapsedRealtimeNanos = 1 }
    private fun count(path: String) = seen.count { it.first == path }

    @Test fun serverAddresses() {
        assertEquals("http://192.168.1.5:8420", Net.cleanServer("192.168.1.5:8420"))
        assertEquals("https://pring.example.com", Net.cleanServer(" pring.example.com/pair "))
        assertEquals("http://nas.local:8420", Net.cleanServer("http://nas.local:8420/"))
        assertNull(Net.cleanServer("http://pring.example.com"))
        assertNull(Net.cleanServer("http://8.8.8.8"))
        assertNull(Net.cleanServer("http://192.168.1.5@evil.com"))
        assertNull(Net.cleanServer("http://10.0.0.1.evil.com"))
        assertNull(Net.cleanServer("http://fd.evil.com"))
    }

    @Test fun offlineFixesAreKeptThenSentOnce() {
        online = false
        repeat(3) { Engine.onFix(fix(1000L + it, 40.0)) }; settle()
        assertEquals(3, Engine.queue.size()); assertNotNull(Engine.lastError)
        online = true
        Engine.onFix(fix(5000, 40.1)); settle()
        assertEquals(0, Engine.queue.size()); assertNull(Engine.lastError)
        assertEquals(listOf(4), seen.filter { it.first == "/api/points" }.map { it.second.getJSONArray("points").length() })
    }

    @Test fun callForHelpRetriesUntilDelivered() {
        online = false
        Engine.callForHelp(); settle()
        assertNotNull(Engine.store.sosId); assertFalse(Engine.store.sosSent)
        settle(10_000); online = true; settle(4_000)
        assertTrue(Engine.store.sosSent); assertEquals(1, count("/api/sos"))
        settle(20_000); assertEquals(1, count("/api/sos"))
        online = false; Engine.imSafe(); settle()
        assertNotNull(Engine.store.sosId)
        online = true; settle(4_000)
        assertNull(Engine.store.sosId)
    }

    @Test fun someoneElsesCallAlarmsOnceAndStops() {
        val nm = shadowOf(app.getSystemService(NotificationManager::class.java))
        active = JSONArray().put(alert("a1", 9, "Lee"))
        repeat(3) { Engine.onFix(fix(1000L + it, 40.0)); settle() }
        val n = nm.getNotification("a1", 4)
        assertNotNull(n.fullScreenIntent); assertEquals("Lee needs help", shadowOf(n).contentTitle)
        assertEquals(1, count("/api/sos/a1/reply"))
        Engine.silence("a1", true); settle()
        assertEquals(2, count("/api/sos/a1/reply"))
        active = JSONArray()
        Engine.onFix(fix(9000, 40.0)); settle()
        assertNull(nm.getNotification("a1", 4)); assertTrue(Engine.alerts.isEmpty())
    }

    @Test fun pingRingsOnceAndAnswers() {
        val m = JSONObject().put("type", "ping").put("ping", JSONObject("""{"id":"p1","from_name":"Alex","created":1}""")).toString()
        repeat(2) { Engine.onMessage(m) }; settle()
        val n = shadowOf(app.getSystemService(NotificationManager::class.java)).getNotification("p1", 3)
        assertEquals("Alex is pinging you", shadowOf(n).contentTitle)
        Engine.answerPing("p1"); settle()
        assertEquals("answered", seen.last().second.getString("state"))
    }

    @Test fun pace() {
        val p = Pace(); val s = Engine.store
        p.moved(fix(1, 40.0), 0)
        assertEquals(15_000, p.interval(s, 299_000)); assertEquals(60_000, p.interval(s, 300_000))
        p.moved(fix(2, 40.002), 310_000); assertEquals(15_000, p.interval(s, 311_000))
        s.sosId = "x"; assertEquals(5_000, p.interval(s, 999_000))
    }

    @Test fun gpsPausesOnlyWhileThePhoneLiesStill() {
        val r = Rest(); var now = 1_000_000L
        fun lie(seconds: Int, shake: Float = 0f) { repeat(seconds * 5) { now += 200; r.sample(.02f * (it % 2) + shake, 0f, 9.8f, now) } }
        fun at(lat: Double, acc: Float = 12f, v: Float = 0f) = r.fix(fix(now, lat).apply { accuracy = acc; speed = v }, now)
        assertFalse("nothing known yet", r.begin(now))
        at(40.0); lie(30); at(40.0); assertFalse("too soon", r.begin(now))
        lie(31); at(40.0001, 8f); assertTrue(r.begin(now))
        val p = r.report(); assertEquals("the best position measured here", 8f, p.accuracy, 0f); assertEquals(0f, p.speed, 0f)
        assertTrue("as of now", System.currentTimeMillis() - p.time < 5_000)
        // GPS wandering a little, or a worse position from Wi-Fi, is not movement and doesn't move the person on the map.
        assertFalse(at(40.0003, 30f)); assertTrue(r.resting); assertEquals(40.0001, r.report().latitude, 0.0)
        // Picked up: over at once, and not again before another quiet minute.
        now += 200; assertTrue(r.sample(.4f, 0f, 9.8f, now)); assertFalse(r.resting); assertFalse(r.begin(now))
        lie(61); at(40.0001, 8f); assertTrue(r.begin(now))
        // GPS says otherwise, for example on a very smooth train: believed at once.
        assertTrue(at(40.01, 10f, 20f)); assertFalse(r.begin(now))
        // Moving smoothly without a single jolt never starts a rest.
        repeat(20) { lie(15); at(40.01 + it * .003, 10f, 22f); assertFalse(r.begin(now)) }
        // No motion sensor, or one that fell asleep, means no pause.
        lie(10); at(40.2); lie(61); at(40.2); now += Rest.DEAF + 1; assertTrue(r.deaf(now)); assertFalse(r.begin(now))
        lie(61); at(40.2, 400f); val vague = Rest(); assertFalse(vague.begin(now))
    }

    /** The whole service: reports keep coming every interval while GPS rests, and it is back at the first movement and for a call for help. */
    @Test fun reportsGoOnWhileGpsRests() {
        shadowOf(app).grantPermissions(android.Manifest.permission.ACCESS_FINE_LOCATION, android.Manifest.permission.ACCESS_COARSE_LOCATION, android.Manifest.permission.ACCESS_BACKGROUND_LOCATION)
        val sm = app.getSystemService(android.hardware.SensorManager::class.java); val sensor = org.robolectric.shadows.ShadowSensor.newInstance(android.hardware.Sensor.TYPE_ACCELEROMETER)
        shadowOf(sm).addSensor(sensor); val lm = app.getSystemService(android.location.LocationManager::class.java)
        shadowOf(lm).setProviderEnabled(android.location.LocationManager.GPS_PROVIDER, true); shadowOf(lm).setLocationEnabled(true)
        val gps = { shadowOf(lm).getLocationRequests(android.location.LocationManager.GPS_PROVIDER).isNotEmpty() }
        val points = { synchronized(seen) { seen.filter { it.first == "/api/points" }.sumOf { it.second.getJSONArray("points").length() } } }
        fun pass(seconds: Int, x: Float = 0f, fixes: Boolean = true) { repeat(seconds * 5) {
            org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofMillis(200))
            shadowOf(sm).sendSensorEventToListeners(org.robolectric.shadows.ShadowSensorManager.createSensorEvent(3, android.hardware.Sensor.TYPE_ACCELEROMETER).apply { values[0] = x; values[2] = 9.8f })
            if (fixes && it % 75 == 74 && gps()) shadowOf(lm).simulateLocation(fix(System.currentTimeMillis(), 40.0).apply { accuracy = 8f; elapsedRealtimeNanos = android.os.SystemClock.elapsedRealtimeNanos() })
            shadowOf(android.os.Looper.getMainLooper()).idle()
        }; settle() }
        val service = org.robolectric.Robolectric.buildService(TrackerService::class.java).create().startCommand(0, 1)
        try {
            assertTrue(gps()); pass(100); assertFalse("lying still for more than a minute", gps())
            val before = points(); pass(60, fixes = false); assertTrue("reports go on: ${points() - before}", points() - before >= 3)
            pass(1, x = 1f); assertTrue("moved", gps())
            pass(100); assertFalse(gps())
            Engine.store.sosId = "s"; Engine.onConfig!!(); assertTrue("never in an emergency", gps()); Engine.store.sosId = null; Engine.onConfig!!()
        } finally { Engine.store.sosId = null; service.destroy() }
        assertNull(Engine.uploaded)
    }

    @Test fun oneAlertGrowsWithoutAnotherSound() {
        val n = shadowOf(app.getSystemService(NotificationManager::class.java))
        fun say(name: String, more: String = "") { Engine.onMessage("""{"type":"notice","notice":{"id":77,"ts":1,"user_id":3,"name":"$name","kind":"arrive","place":"Home","value":null,"note":null$more}}"""); settle() }
        say("Alex and Casey"); assertEquals("Alex and Casey arrived at Home", shadowOf(n.getNotification("77", 7)).contentTitle)
        app.getSystemService(NotificationManager::class.java).cancel("77", 7); say("Alex and Casey"); assertNull("the same one isn't shown twice", n.getNotification("77", 7))
        say("Alex, Casey and Riley", ""","quiet":true"""); val x = n.getNotification("77", 7)
        assertEquals("Alex, Casey and Riley arrived at Home", shadowOf(x).contentTitle); assertEquals("silent", "silent", x.group)
        Notify.noticeDone("77")
    }

    private fun ask(path: String, method: String = "GET") = Engine.bridge.handle(JSONObject().put("id", 1).put("path", path).put("method", method))

    @Test fun mapOpensFromThePhoneWhenTheServerIsGone() {
        val now = System.currentTimeMillis()
        val people = """[{"id":2,"name":"Sam","avatar":"fox","spot":null,"fix":null},{"id":3,"name":"Dana","avatar":"cat","spot":null,"fix":null}]"""
        Engine.mirror.setState(JSONObject("""{"type":"state","now":$now,"people":$people,"places":[],"sos":[],"config":{}}"""))
        Engine.mirror.apply(JSONObject("""{"type":"person","person":{"id":3,"name":"Dana B","avatar":"cat"}}"""))
        Engine.mirror.flush()
        Engine.mirror.save("last-2", JSONObject("""{"points":[[1000,40.0,-75.0,5,0]],"segments":[]}"""))
        online = false
        Engine.onFix(fix(now - 60_000, 40.5)); settle()
        val s = ask("state")
        assertTrue(s.getLong("saved") >= now); assertEquals("Dana B", s.getJSONObject("data").getJSONArray("people").getJSONObject(1).getString("name"))
        assertEquals("Dana B", Mirror(app).state()!!.getJSONArray("people").getJSONObject(1).getString("name")) // survives a restart
        val h = ask("people/2/history?start=${now - 86_400_000}&end=$now")
        val pts = h.getJSONObject("data").getJSONArray("points")
        assertEquals(2, pts.length()); assertEquals(40.5, pts.getJSONArray(1).getDouble(1), 0.0) // my own unsent position is included
        assertTrue(ask("people/3/history?start=5&end=9").getString("error").isNotEmpty())
        assertTrue(ask("people/3/ping", "POST").getString("error").isNotEmpty())
        val me = Engine.bridge.me(Engine.lastFix)!!
        assertEquals("Sam", me.getString("name")); assertEquals(40.5, me.getJSONObject("fix").getDouble("lat"), 0.0)
    }

    @Test fun mapSquaresAreKeptAndEnlarged() {
        val t = Tiles(app); t.clear()
        val png = java.io.ByteArrayOutputStream().also { Bitmap.createBitmap(256, 256, Bitmap.Config.ARGB_8888).compress(Bitmap.CompressFormat.PNG, 100, it) }.toByteArray()
        assertArrayEquals(png, t.get(10, 300, 400, true) { png to false })
        assertArrayEquals(png, t.get(10, 300, 400, false) { fail("already on the phone"); null })
        assertNotNull(t.get(12, 1201, 1602, false) { null })
        assertNull(t.get(12, 5, 5, false) { null })
        // Photos live beside the streets, and a stand-in isn't kept.
        val asked = ArrayList<String>()
        repeat(2) { assertArrayEquals(png, t.get(10, 300, 400, true, "photo/") { p -> asked += p; png to (asked.size == 1) }) }
        assertArrayEquals(png, t.get(10, 300, 400, true, "photo/") { fail("already on the phone"); null })
        assertEquals(listOf("photo/10/300/400", "photo/10/300/400"), asked)
        assertNull(t.get(10, 300, 400, false, "hybrid/") { null })
    }

    @Test fun suggestsAPlaceOnce() {
        val nm = shadowOf(app.getSystemService(NotificationManager::class.java))
        val sync = syncBody().put("suggestions", JSONArray("""[{"id":4,"user_id":2,"name":"Sam","lat":40.0,"lon":-75.0,"visits":3,"address":"12 Elm St"}]"""))
        Engine.handler.post { Engine.sync(sync) }; settle()
        val n = nm.getNotification("4", 12)
        assertEquals("You've been here 3 times", shadowOf(n).contentTitle); assertEquals("Create a place for it in Pring?", shadowOf(n).contentText)
        assertEquals(4L, shadowOf(n.contentIntent).savedIntent.getLongExtra("suggest", 0))
        assertEquals("seen", seen.last { it.first == "/api/suggestions/4" }.second.getString("answer"))
        n.actions[1].actionIntent.send(); shadowOf(Looper.getMainLooper()).idle(); settle()
        assertEquals("no", seen.last { it.first == "/api/suggestions/4" }.second.getString("answer")); assertNull(nm.getNotification("4", 12))
        Engine.handler.post { Engine.sync(sync) }; settle()
        assertNull("only once", nm.getNotification("4", 12))
    }

    @Test fun updatesWaitForAGoodMoment() {
        val sum = java.security.MessageDigest.getInstance("SHA-256").digest("new build".toByteArray()).joinToString("") { "%02x".format(it) }
        val app1 = JSONObject().put("code", 99).put("name", "9").put("size", 9).put("sha256", sum); val s = Engine.store
        shadowOf(app.packageManager).setCanRequestPackageInstalls(false); Engine.visible = 1; val now = System.currentTimeMillis() + 1000
        Updater.offered(JSONObject(app1.toString()).put("code", BuildConfig.VERSION_CODE)); assertFalse(Updater.ready(now))
        Updater.offered(app1); assertTrue("downloading needs no permission and no closed app", Updater.ready(now)); assertFalse(Updater.needsLeave)
        s.sosId = "x"; assertFalse(Updater.ready(now)); s.sosId = null
        s.config = config().put("auto_update", false); assertFalse(Updater.ready(now)); assertEquals("off", Updater.report().getString("state")); s.config = config()
        assertNull(Updater.fetch(JSONObject(app1.toString()).put("sha256", "00"))); assertNull(Updater.fetch(JSONObject(app1.toString()).put("size", 4)))
        assertEquals("new build", Updater.fetch(app1)!!.readText())
        // Downloaded. From here it is about Android's installer.
        assertFalse(Updater.ready(now)); assertTrue(Updater.needsLeave); assertEquals("permission", Updater.report().getString("state"))
        shadowOf(app.packageManager).setCanRequestPackageInstalls(true); assertEquals("open", Updater.report().getString("state"))
        Engine.visible = 0; assertTrue(Updater.ready(now)); assertEquals("soon", Updater.report().getString("state"))
        s.updateTried = now; s.updateTries = 1; assertFalse(Updater.ready(now + 60_000)); assertTrue(Updater.ready(now + 3_700_000))
        // Asked for by an admin: even with the app open. Never during a call for help, and the same request doesn't loop.
        Engine.visible = 1; val ask = JSONObject(app1.toString()).put("force", 5L); Updater.offered(ask); assertTrue(Updater.ready(now))
        s.sosId = "x"; assertFalse(Updater.ready(now)); assertEquals("sos", Updater.report().getString("state")); s.sosId = null
        s.updateTried = now; s.updateTries = 1; Updater.ended("failed:No room"); settle(); Updater.offered(ask)
        assertFalse(Updater.ready(now + 60_000)); assertEquals("No room", Updater.report().getString("note"))
        Updater.offered(JSONObject(ask.toString()).put("force", 6L)); assertTrue("asked again", Updater.ready(now)); Engine.visible = 0
        Updater.offered(null); assertEquals("current", Updater.report().getString("state"))
    }

    /** A build as the server makes it: a zip with the screens in assets/, signed with some key. */
    private fun build(key: String, vararg files: Pair<String, String>): java.io.File {
        val dir = java.io.File("build/test-keys").apply { mkdirs() }; val ks = java.io.File(dir, "$key.p12")
        if (!ks.isFile) assertEquals(0, ProcessBuilder(System.getProperty("java.home") + "/bin/keytool", "-genkeypair", "-keystore", ks.path, "-storetype", "PKCS12", "-alias", "k",
            "-keyalg", "RSA", "-keysize", "2048", "-validity", "9999", "-storepass", "password", "-dname", "CN=$key").inheritIO().start().waitFor())
        val store = java.security.KeyStore.getInstance("PKCS12").apply { ks.inputStream().use { load(it, "password".toCharArray()) } }
        val plain = java.io.File.createTempFile("plain", ".apk"); val out = java.io.File.createTempFile("signed", ".apk")
        java.util.zip.ZipOutputStream(plain.outputStream()).use { z -> z.putNextEntry(java.util.zip.ZipEntry("AndroidManifest.xml")); z.write(manifest); z.closeEntry(); files.forEach { (n, t) -> z.putNextEntry(java.util.zip.ZipEntry(n)); z.write(t.toByteArray()); z.closeEntry() } }
        val cert = store.getCertificate("k") as java.security.cert.X509Certificate; certs[key] = java.security.MessageDigest.getInstance("SHA-256").digest(cert.encoded).joinToString("") { "%02x".format(it) }
        com.android.apksig.ApkSigner.Builder(listOf(com.android.apksig.ApkSigner.SignerConfig.Builder("k", store.getKey("k", "password".toCharArray()) as java.security.PrivateKey, listOf(cert)).build()))
            .setInputApk(plain).setOutputApk(out).setMinSdkVersion(26).setV1SigningEnabled(false).setV2SigningEnabled(true).build().sign()
        return out
    }
    private val certs = HashMap<String, String>()
    /** The app's own, as compiled for these tests. */
    private val manifest by lazy {
        val p = java.util.Properties().apply { PringTest::class.java.getResourceAsStream("/com/android/tools/test_config.properties").use { load(it) } }
        java.util.zip.ZipFile(p.getProperty("android_resource_apk")).use { z -> z.getInputStream(z.getEntry("AndroidManifest.xml")).readBytes() }
    }
    private fun screens(version: String, needs: Int = 1) = arrayOf("assets/version.json" to """{"version":"$version","needs":$needs}""", "assets/index.html" to "page $version", "assets/app.js" to "js", "classes.dex" to "code")

    @Test fun newScreensNeedNoInstaller() {
        val first = build("ours", *screens("9.0")); val was = Ui.own; Ui.own = { setOf(certs["ours"]!!) }
        try {
            assertTrue(Ui.trusted(app, first))
            assertFalse("someone else's key", Ui.trusted(app, build("theirs", *screens("9.0"))))
            val bent = java.io.File.createTempFile("bent", ".apk").apply { val b = first.readBytes(); val i = String(b, Charsets.ISO_8859_1).indexOf("version.json") - 8; b[i] = (b[i] + 1).toByte(); writeBytes(b) }
            assertFalse("changed after signing", Ui.trusted(app, bent)); assertFalse(Ui.trusted(app, java.io.File.createTempFile("not", ".apk")))

            // Only the screens changed: that is the whole update.
            shadowOf(app.packageManager).setCanRequestPackageInstalls(false); Engine.visible = 1; apk = first.readBytes()
            fun offer(f: java.io.File, code: Int, made: String) = JSONObject().put("code", code).put("name", "x").put("size", f.length()).put("native", made)
                .put("sha256", java.security.MessageDigest.getInstance("SHA-256").digest(f.readBytes()).joinToString("") { "%02x".format(it) })
            offer(first, 900, BuildConfig.NATIVE).let { onOffer = it; settle(); Updater.offered(it); assertTrue(Updater.ready(System.currentTimeMillis())); Updater.update(it) }
            assertEquals("page 9.0", Ui.open(app, "index.html").reader().readText()); assertEquals("9.0 (900)", Net.VERSION); assertNull(Updater.waiting)
            assertThrows(java.io.IOException::class.java) { Ui.open(app, "../../shared_prefs/pring.xml") }
            Ui.init(app); assertEquals("after a restart", "9.0 (900)", Net.VERSION); Engine.store.clear(); assertEquals("after leaving the server", 900, Engine.store.uiCode)
            Engine.store.apply { server = web.url("/").toString().trimEnd('/'); token = "t"; personId = 2; config = config() }

            // The app underneath changed too: the screens go first, the rest waits for Android.
            val second = build("ours", *screens("9.1")); apk = second.readBytes()
            offer(second, 901, "other").let { onOffer = it; settle(); Updater.offered(it); Updater.update(it) }
            assertEquals("page 9.1", Ui.open(app, "index.html").reader().readText()); assertEquals(BuildConfig.VERSION_CODE, Ui.build); assertEquals("permission", Updater.report().getString("state"))

            // Screens that need a newer app are left alone, and ones that never open are dropped for good.
            val third = build("ours", *screens("9.2", needs = Ui.API + 1)); assertFalse(Ui.adopt(third, 902, "other")); assertEquals(901, Ui.code)
            assertFalse(Ui.proven); Ui.discard(); assertEquals(0, Ui.code); assertFalse(Ui.adopt(second, 901, "other"))
            assertThrows(java.io.IOException::class.java) { Ui.adopt(build("ours", "assets/../../evil" to "x"), 903, "x") }
        } finally { Ui.own = was; apk = null; onOffer = null; settle(); Engine.visible = 0; Updater.offered(null); Engine.store.apply { uiCode = 0; uiGood = 0; uiBad = 0 }; Ui.init(app) }
    }

    @Test fun everyAlertHasItsOwnSound() {
        val m = app.getSystemService(android.app.NotificationManager::class.java); val s = Engine.store
        fun sound(k: Tones.Kind) = m.getNotificationChannel(Notify.channel(k))?.sound?.toString()
        assertEquals("no two alike", Tones.Kind.entries.size, Tones.Kind.entries.map { Tones.current(app, it) }.toSet().size)
        Tones.own.keys.forEach { assertTrue(it, app.resources.getIdentifier(it, "raw", app.packageName) != 0) }

        // Coming from an older version: its channels go, and what the person had set on them stays.
        m.deleteNotificationChannel(Notify.channel(Tones.Kind.NEWS))
        m.createNotificationChannel(android.app.NotificationChannel("news", "Old", android.app.NotificationManager.IMPORTANCE_LOW)); Notify.channels(app)
        assertNull(m.getNotificationChannel("news")); assertEquals(android.app.NotificationManager.IMPORTANCE_LOW, m.getNotificationChannel(Notify.channel(Tones.Kind.NEWS)).importance)

        val before = Notify.channel(Tones.Kind.PING); assertTrue(sound(Tones.Kind.PING)!!.endsWith("/raw/pring"))
        Tones.set(app, Tones.Kind.PING, "doorbell")
        assertNull("the old one is gone", m.getNotificationChannel(before)); assertTrue(sound(Tones.Kind.PING)!!.endsWith("/raw/doorbell")); assertEquals("doorbell", Tones.current(app, Tones.Kind.PING))
        Notify.ping("tone", "Alex"); assertEquals(Notify.channel(Tones.Kind.PING), m.activeNotifications.first { it.tag == "tone" }.notification.channelId); Notify.pingDone("tone")
        Tones.set(app, Tones.Kind.PING, Tones.SILENT); assertNull(sound(Tones.Kind.PING)); assertEquals(Tones.SILENT, Tones.current(app, Tones.Kind.PING))
        Tones.set(app, Tones.Kind.PING, "content://media/internal/audio/media/7"); assertEquals("content://media/internal/audio/media/7", sound(Tones.Kind.PING))
        // Alarms can't be silenced, and nothing but a tone or a sound of the phone is accepted.
        for ((k, t) in listOf(Tones.Kind.HELP to Tones.SILENT, Tones.Kind.FIND to Tones.SILENT, Tones.Kind.PING to "file:///data/x", Tones.Kind.PING to "https://x.test/a.ogg"))
            assertThrows(IllegalArgumentException::class.java) { Tones.set(app, k, t) }
        Tones.set(app, Tones.Kind.FIND, "sonar"); assertEquals("bells", Tones.current(app, Tones.Kind.RING)); assertEquals("sonar", Tones.current(app, Tones.Kind.FIND))
        val l = Tones.list(app).getJSONArray("kinds"); assertEquals("Sonar", l.getJSONObject(2).getString("name")); assertFalse(l.getJSONObject(2).getBoolean("silent"))

        val kept = listOf(s.server, s.token, s.person); val id = s.personId; val cfg = s.config; s.clear()
        assertEquals("kept when leaving a server", "sonar", Tones.current(app, Tones.Kind.FIND)); s.server = kept[0]; s.token = kept[1]; s.person = kept[2]; s.personId = id; s.config = cfg
        Tones.set(app, Tones.Kind.PING, "pring"); Tones.set(app, Tones.Kind.FIND, "whistle")
    }

    @Test fun thePackedScreensFitThisApp() = assertTrue(JSONObject(app.assets.open("version.json").reader().readText()).getInt("needs") <= Ui.API)

    private fun at(h: Int, m: Int) = java.util.Calendar.getInstance().apply { set(2026, 8, 14, h, m, 0); set(java.util.Calendar.MILLISECOND, 0) }.timeInMillis

    @Test fun readsTheArrivalTimeFromNavigation() {
        val now = at(20, 27)
        fun r(vararg l: String) = Navigation.read(l.toList(), now)
        assertEquals(Navigation.Reading(at(20, 41), 8368), r("14 min · 5.2 mi · 8:41 PM ETA", "Turn right", "500 ft"))
        assertEquals(at(20, 41), r("500 ft", "Main St", "14 min \u2022 8,4 km \u2022 20:41")!!.eta)
        assertEquals(at(20, 41), r("14\u00a0min · 5 mi · 8:41\u202fETA")!!.eta) // no am or pm: the time left decides
        assertEquals(at(22, 32), r("2 hr 5 min · 130 mi · 10:32 PM ETA")!!.eta)
        assertEquals(at(0, 40) + 86_400_000, r("4 h 13 min · 400 km · 00:40")!!.eta) // past midnight
        assertEquals(now + 14 * 60_000, r("14 min (5.2 mi)")!!.eta)
        assertNull(r("Turn right onto Main St", "500 ft")); assertNull(r("Sharing your location with Casey until 8:41 PM"))
    }

    @Test fun navigationSessions() {
        Engine.store.nav = true; Navigation.clear(); val maps = "com.google.android.apps.maps"; val line = listOf("14 min · 5.2 mi · 8:41 PM ETA"); val now = at(20, 27)
        assertFalse(Navigation.shown("com.example.chat", line, true, now, 1000)); assertNull(Navigation.report(1000))
        assertFalse("location sharing, not a drive", Navigation.shown(maps, listOf("Sharing your location"), false, now, 1000))
        assertTrue(Navigation.shown(maps, line, true, now, 1000)); val since = Navigation.report(1000)!!.getLong("since")
        Navigation.gone(maps, 5000); assertNotNull("rerouting", Navigation.report(20_000))
        assertFalse(Navigation.shown(maps, line, true, now + 20_000, 21_000)); assertEquals(since, Navigation.report(21_000)!!.getLong("since"))
        Navigation.gone(maps, 30_000); assertNull(Navigation.report(80_000))
        assertTrue(Navigation.shown(maps, line, true, now + 90_000, 90_000)); Navigation.clear()
    }

    @Test fun loudPingRingsUntilAnswered() {
        val audio = app.getSystemService(android.media.AudioManager::class.java); val alarm = android.media.AudioManager.STREAM_ALARM
        audio.setStreamVolume(alarm, 1, 0)
        Engine.onMessage("""{"type":"ping","ping":{"id":"p9","from_name":"Alex","created":1,"loud":1,"message":"Call me"}}"""); settle()
        assertEquals("Call me", Ring.now!!.message); assertEquals(audio.getStreamMaxVolume(alarm), audio.getStreamVolume(alarm))
        Robolectric.buildActivity(RingActivity::class.java).setup().get().let { a ->
            val v = a.window.decorView; val b = Bitmap.createBitmap(v.width, v.height, Bitmap.Config.ARGB_8888); v.draw(android.graphics.Canvas(b)); java.io.File("build/screens").mkdirs()
            java.io.File("build/screens/ring.png").outputStream().use { b.compress(Bitmap.CompressFormat.PNG, 100, it) }; a.finish()
        }
        Engine.onMessage("""{"type":"ping_stop","id":"other"}"""); settle(); assertNotNull(Ring.now)
        Ring.answer(); settle(); settle()
        assertNull(Ring.now); assertEquals(1, audio.getStreamVolume(alarm))
        assertTrue(seen.any { it.first == "/api/pings/p9" && it.second.optString("state") == "answered" })
        Engine.onMessage("""{"type":"ping","ping":{"id":"p10","from_name":"Alex","created":1,"loud":1,"message":""}}"""); settle()
        Engine.onMessage("""{"type":"ping_stop","id":"p10"}"""); settle(); assertNull(Ring.now)
    }

    @Test fun widgetShowsEveryone() {
        val now = System.currentTimeMillis()
        Engine.mirror.setState(JSONObject("""{"now":$now,"people":[{"id":2,"name":"Sam","color":"#1769C7","paired":true,"gps":"ok","last_seen":$now,"fix":{},"spot":{"kind":"place","name":"Home","since":${now - 3_600_000}}},
            {"id":3,"name":"Dana","color":"#C2347A","paired":true,"gps":"ok","last_seen":$now,"fix":{},"spot":{"kind":"moving"},"trip":{"name":"Home","eta":${now + 900_000}}}],"places":[],"sos":[]}"""))
        val w = shadowOf(android.appwidget.AppWidgetManager.getInstance(app)); val id = w.createWidget(Widget::class.java, R.layout.widget); settle(); Widget.redraw(app)
        val v = w.getViewFor(id); val rows = v.findViewById<android.view.ViewGroup>(R.id.rows)
        fun text(i: Int, r: Int) = rows.getChildAt(i).findViewById<android.widget.TextView>(r).text.toString()
        assertTrue(Widget.used(app)); assertEquals("me last", "Dana", text(0, R.id.name)); assertTrue(text(0, R.id.where), text(0, R.id.where).startsWith("To Home, arrives"))
        if (rows.childCount > 1) assertTrue(text(1, R.id.where).startsWith("Home since"))
        v.measure(android.view.View.MeasureSpec.makeMeasureSpec(720, android.view.View.MeasureSpec.EXACTLY), android.view.View.MeasureSpec.makeMeasureSpec(420, android.view.View.MeasureSpec.EXACTLY)); v.layout(0, 0, 720, 420)
        val b = Bitmap.createBitmap(720, 420, Bitmap.Config.ARGB_8888); v.draw(android.graphics.Canvas(b)); java.io.File("build/screens").mkdirs()
        java.io.File("build/screens/widget.png").outputStream().use { b.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    @Test fun sharingNoticeStaysOutOfTheWay() {
        assertTrue("nothing to press by accident", Notify.tracking().actions.isNullOrEmpty())
        val n = Notify.tracking()
        assertEquals("can be swiped away", 0, n.flags and android.app.Notification.FLAG_ONGOING_EVENT)
        val m = app.getSystemService(android.app.NotificationManager::class.java)
        assertFalse(Access.quiet(app))
        m.createNotificationChannel(android.app.NotificationChannel("x", "x", 0)) // Robolectric applies the importance as the person's own choice would
        shadowOf(m).let { _ -> m.deleteNotificationChannel(Notify.TRACKING); m.createNotificationChannel(android.app.NotificationChannel(Notify.TRACKING, "t", android.app.NotificationManager.IMPORTANCE_NONE)) }
        assertTrue(Access.quiet(app))
        m.deleteNotificationChannel(Notify.TRACKING); Notify.channels(app)
    }

    @Test fun featuresAreOnUntilTurnedOff() {
        val s = Engine.store
        assertTrue(s.crash && s.hideNote); assertFalse("needs notification access, so only by choice", s.nav)
        Navigation.clear(); Navigation.shown("com.google.android.apps.maps", listOf("14 min · 5.2 mi · 8:41 PM ETA"), true); assertNull(Navigation.report()) // off means off
        s.nav = true; assertNotNull(Navigation.report()); Navigation.clear()
    }

    @Test fun serverAddressCanChange() {
        val here = Engine.store.server!!; val other = here.replace("localhost", "127.0.0.1")
        assertNull(Net.problem(app, other, "t", 2)); assertNotNull(Net.problem(app, other, "t", 7)); assertNotNull(Net.problem(app, "http://127.0.0.1:1", "t", 2))
        Engine.changeServer(other); settle()
        assertEquals(other, Engine.store.server); assertEquals(1, count("/api/points")); assertTrue(Engine.store.paired)
    }

    @Test fun peopleWeMayNoLongerSeeLeaveThePhone() {
        val m = Engine.mirror; val state = { ids: String -> JSONObject("""{"now":1,"people":[$ids],"places":[],"sos":[]}""") }
        m.setState(state("""{"id":2},{"id":3}""")); m.save("last-3", JSONObject("{}")); m.save("day-3-99", JSONObject("{}")); m.save("last-2", JSONObject("{}"))
        m.photo("people/3/photo/ab") { ByteArray(1) }
        m.setState(state("""{"id":2}"""))
        assertNull(m.load("last-3")); assertNull(m.load("day-3-99")); assertNull(m.photo("people/3/photo/ab") { null }); assertNotNull(m.load("last-2"))
    }

    private class Ride { val seen = ArrayList<String>(); var crashes = 0; val l = DriveLogic({ k, _ -> seen += k }, { crashes++ }); var t = 1_000_000L
        fun drive(v: Double, screen: Boolean = false, jolt: Double = 0.3) { repeat(750) { t += 20; l.motion(t, jolt, jolt) }; l.fix(t, v, screen) } } // 15 s

    @Test fun drivingEventsNeedBothSensors() {
        val r = Ride(); r.drive(15.0); r.drive(15.0)
        r.drive(9.0); assertTrue("slowing gently", r.seen.isEmpty())
        r.drive(9.0, jolt = 5.0); assertTrue("phone sliding about", r.seen.isEmpty())
        r.drive(2.0, jolt = 5.0); r.drive(9.0, jolt = 4.0); assertEquals(listOf("brake", "accel"), r.seen)
        r.drive(15.0); r.drive(15.0, screen = true); r.drive(15.0, screen = true); r.drive(15.0); assertEquals("phone", r.seen.last())
    }

    @Test fun crashNeedsSpeedImpactAndAStop() {
        fun hit(r: Ride) = r.l.motion(r.t + 5, 40.0, 60.0)
        Ride().apply { l.watchCrash = true; drive(20.0); assertTrue(hit(this)); drive(0.5); assertEquals(1, crashes); drive(0.0); assertEquals(1, crashes) }
        Ride().apply { l.watchCrash = true; drive(20.0); hit(this); drive(20.0); drive(0.0); assertEquals("dropped phone", 0, crashes) }
        Ride().apply { l.watchCrash = true; drive(5.0); assertFalse(hit(this)); drive(0.0); assertEquals("too slow", 0, crashes) }
        Ride().apply { drive(20.0); hit(this); drive(0.0); assertEquals("turned off", 0, crashes) }
    }

    @Test fun suspectedCrashWaitsForAnAnswer() {
        val main = shadowOf(Looper.getMainLooper())
        Crash.suspected(); main.idle(); assertTrue(Crash.until > 0); Crash.fine()
        main.idleFor(java.time.Duration.ofSeconds(40)); settle(); assertNull(Engine.store.sosId)
        Crash.suspected(); main.idle(); main.idleFor(java.time.Duration.ofSeconds(31)); settle()
        assertNotNull(Engine.store.sosId); assertEquals("crash", seen.first { it.first == "/api/sos" }.second.getString("reason"))
    }

    @Test fun setupRunsFromOneButton() {
        val perms = android.Manifest.permission.ACCESS_FINE_LOCATION
        shadowOf(app.getSystemService(android.os.PowerManager::class.java)).setIgnoringBatteryOptimizations(app.packageName, false)
        val go = Robolectric.buildActivity(PhoneActivity::class.java, android.content.Intent(app, PhoneActivity::class.java).putExtra("go", true)).setup().get(); settle()
        val first = shadowOf(go).lastRequestedPermission.requestedPermissions.toList()
        assertTrue("one question for both", perms in first && android.Manifest.permission.POST_NOTIFICATIONS in first)
        /* Android marks a question as finished before it reports the answer, and allows only one at a time. */
        fun answer(asked: Array<String>) {
            android.app.Activity::class.java.getDeclaredField("mHasCurrentPermissionsRequest").apply { isAccessible = true }.setBoolean(go, false)
            go.onRequestPermissionsResult(shadowOf(go).lastRequestedPermission.requestCode, asked, IntArray(asked.size)); settle()
        }
        // Said yes: the next question follows by itself.
        shadowOf(app).grantPermissions(perms, android.Manifest.permission.ACCESS_COARSE_LOCATION, android.Manifest.permission.POST_NOTIFICATIONS)
        answer(first.toTypedArray())
        assertEquals(listOf(android.Manifest.permission.ACCESS_BACKGROUND_LOCATION), shadowOf(go).lastRequestedPermission.requestedPermissions.toList())
        shadowOf(app).grantPermissions(android.Manifest.permission.ACCESS_BACKGROUND_LOCATION)
        answer(arrayOf(android.Manifest.permission.ACCESS_BACKGROUND_LOCATION))
        val opened = generateSequence { shadowOf(go).nextStartedActivityForResult }.map { it.intent.action }.toList()
        assertEquals(android.provider.Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, opened.first()) // newest first
        assertTrue(Access.missing(app) <= 3) // hiding the notification, texting and trip mode are never part of it
        shadowOf(app).denyPermissions(perms, android.Manifest.permission.ACCESS_BACKGROUND_LOCATION)
    }

    @Test fun textForHelpNeedsNoPermission() {
        Engine.store.contacts = JSONArray("""[{"name":"Dana","number":"+1 555-0100"},{"name":"Lee","number":"555 0101"}]""")
        online = false; Engine.onFix(fix(1000, 40.0)); settle(); Engine.callForHelp(); settle()
        val i = Texting.compose()
        assertEquals("smsto:+15550100;5550101", android.net.Uri.decode(i.dataString)); val text = i.getStringExtra("sms_body")!!
        assertTrue(text, text.startsWith("Sam needs help") && "q=40.00000,-75.00000" in text)
        val asks = app.packageManager.getPackageInfo(app.packageName, android.content.pm.PackageManager.GET_PERMISSIONS).requestedPermissions!!.toList()
        assertTrue(asks.toString(), asks.none { "SMS" in it || "CONTACTS" in it || "CALL" in it || "STORAGE" in it })
        online = true
    }

    @Test fun alertsShowOnceAndAreConfirmed() {
        val m = JSONObject("""{"type":"notice","notice":{"id":7,"ts":1000,"user_id":9,"name":"Lee","kind":"arrive","place":"School","value":null}}""").toString()
        repeat(2) { Engine.onMessage(m) }; settle()
        val n = shadowOf(app.getSystemService(NotificationManager::class.java)).getNotification("7", 7)
        assertEquals("Lee arrived at School", shadowOf(n).contentTitle); assertEquals(2, count("/api/notices/seen"))
    }

    @Test fun helpNeedsALongHold() {
        val a = Robolectric.buildActivity(PairActivity::class.java).setup().get(); a.setTheme(R.style.Pring)
        var n = 0; val b = HoldButton(a, null).apply { onHeld = { n++ } }
        a.setContentView(b); val l = shadowOf(Looper.getMainLooper()); l.idle()
        fun touch(what: Int) = b.dispatchTouchEvent(android.view.MotionEvent.obtain(0, 0, what, 5f, 5f, 0))
        fun wait(ms: Long) { l.idleFor(java.time.Duration.ofMillis(ms)); b.draw(Canvas(Bitmap.createBitmap(100, 100, Bitmap.Config.ARGB_8888))); l.idle() }
        touch(0); wait(900); touch(1); wait(3000); b.performClick(); assertEquals(0, n)
        touch(0); wait(2100); assertEquals(1, n)
    }

    @Test fun screensDraw() {
        val out = File("build/screens").apply { mkdirs() }
        fun shot(name: String, a: android.app.Activity) {
            shadowOf(Looper.getMainLooper()).idle()
            val v = a.window.decorView
            v.measure(View.MeasureSpec.makeMeasureSpec(780, View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec(1688, View.MeasureSpec.EXACTLY)); v.layout(0, 0, 780, 1688)
            val b = Bitmap.createBitmap(780, 1688, Bitmap.Config.ARGB_8888); v.draw(Canvas(b))
            File(out, "$name.png").outputStream().use { b.compress(Bitmap.CompressFormat.PNG, 90, it) }
        }
        shot("pair", Robolectric.buildActivity(PairActivity::class.java, Intent(Intent.ACTION_VIEW, Uri.parse("pring://pair?server=http%3A%2F%2F192.168.1.5%3A8420&code=ABCD-EFGH-JKLM"))).setup().get())
        shot("phone", Robolectric.buildActivity(PhoneActivity::class.java).setup().get())
        shot("main", Robolectric.buildActivity(MainActivity::class.java).setup().get())
        val v = DialogHelpBinding.inflate(Robolectric.buildActivity(MainActivity::class.java).setup().get().layoutInflater)
        assertNotNull(v.hold)
        Engine.callForHelp(); settle()
        shot("sos", Robolectric.buildActivity(SosActivity::class.java).setup().get())
        Engine.imSafe(); settle(); Crash.suspected(); shadowOf(Looper.getMainLooper()).idle()
        shot("crash", Robolectric.buildActivity(CrashActivity::class.java).setup().get()); Crash.fine()
        active = JSONArray().put(alert("a2", 9, "Lee")); Engine.onFix(fix(1, 40.0)); settle()
        shot("alarm", Robolectric.buildActivity(AlarmActivity::class.java, Intent().putExtra("id", "a2")).setup().get())
    }
}
