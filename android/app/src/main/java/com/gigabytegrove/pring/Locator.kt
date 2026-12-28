package com.gigabytegrove.pring

import android.annotation.SuppressLint
import android.content.Context
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import androidx.core.location.LocationManagerCompat
import com.google.android.gms.common.ConnectionResult
import com.google.android.gms.common.GoogleApiAvailability
import com.google.android.gms.location.CurrentLocationRequest
import com.google.android.gms.location.Granularity
import com.google.android.gms.location.LocationCallback
import com.google.android.gms.location.LocationRequest
import com.google.android.gms.location.LocationResult
import com.google.android.gms.location.LocationServices
import com.google.android.gms.location.Priority

/** Google's fused GPS + Wi-Fi + sensors when the phone has it, plain GPS otherwise. */
interface Locator {
    /** precise: with GPS. Otherwise from Wi-Fi and cell towers, which is enough to notice that someone left. */
    fun start(intervalMs: Long, precise: Boolean = true)
    fun now()
    /** Asks once, without GPS where that is possible. */
    fun check()
    fun stop()

    companion object {
        fun create(c: Context, on: (Location) -> Unit): Locator =
            if (GoogleApiAvailability.getInstance().isGooglePlayServicesAvailable(c) == ConnectionResult.SUCCESS) Fused(c, on) else Gps(c, on)
    }
}

@SuppressLint("MissingPermission") // TrackerService only starts with permission; losing it later stops the app's process
private class Fused(c: Context, private val on: (Location) -> Unit) : Locator {
    private val api = LocationServices.getFusedLocationProviderClient(c)
    private val cb = object : LocationCallback() { override fun onLocationResult(r: LocationResult) = r.locations.forEach(on) }

    override fun start(intervalMs: Long, precise: Boolean) {
        api.requestLocationUpdates(LocationRequest.Builder(if (precise) Priority.PRIORITY_HIGH_ACCURACY else Priority.PRIORITY_BALANCED_POWER_ACCURACY, intervalMs).setMinUpdateIntervalMillis(intervalMs * 4 / 5)
            .setMaxUpdateDelayMillis(0).setGranularity(Granularity.GRANULARITY_FINE).setWaitForAccurateLocation(precise).build(), cb, Looper.getMainLooper())
    }
    override fun now() = once(Priority.PRIORITY_HIGH_ACCURACY, 20_000)
    override fun check() = once(Priority.PRIORITY_BALANCED_POWER_ACCURACY, 10_000)
    private fun once(priority: Int, ms: Long) {
        api.getCurrentLocation(CurrentLocationRequest.Builder().setPriority(priority).setMaxUpdateAgeMillis(2000).setDurationMillis(ms).build(), null)
            .addOnSuccessListener { l: Location? -> l?.let(on) }
    }
    override fun stop() { api.removeLocationUpdates(cb) }
}

@SuppressLint("MissingPermission")
private class Gps(c: Context, private val on: (Location) -> Unit) : Locator, LocationListener {
    private val lm = c.getSystemService(LocationManager::class.java)
    private var every = 15_000L
    private var lastGps = 0L
    private var running = false; private var precise = true

    private fun usable(p: String) = p in lm.allProviders && lm.isProviderEnabled(p)
    override fun start(intervalMs: Long, precise: Boolean) {
        every = intervalMs; running = true; this.precise = precise; lm.removeUpdates(this)
        val gps = precise || !usable(LocationManager.NETWORK_PROVIDER)
        for (p in listOfNotNull(LocationManager.GPS_PROVIDER.takeIf { gps }, LocationManager.NETWORK_PROVIDER))
            if (p in lm.allProviders) lm.requestLocationUpdates(p, intervalMs, 0f, this, Looper.getMainLooper())
    }
    override fun onLocationChanged(l: Location) {
        // Cell and Wi-Fi positions only fill in when GPS has gone quiet, for example indoors.
        if (l.provider == LocationManager.GPS_PROVIDER) lastGps = l.elapsedRealtimeNanos
        else if (precise && lastGps != 0L && l.elapsedRealtimeNanos - lastGps < every * 3 * 1_000_000) return
        on(l)
    }
    override fun now() {
        if (running && precise) return start(every)
        once(listOf(LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER))
    }
    override fun check() = once(listOf(LocationManager.NETWORK_PROVIDER, LocationManager.GPS_PROVIDER))
    private fun once(order: List<String>) {
        val p = order.firstOrNull(::usable) ?: return
        LocationManagerCompat.getCurrentLocation(lm, p, null as android.os.CancellationSignal?, { Handler(Looper.getMainLooper()).post(it) }) { l: Location? -> l?.let(on) }
    }
    override fun stop() { running = false; lm.removeUpdates(this) }
    override fun onProviderEnabled(p: String) = Unit
    override fun onProviderDisabled(p: String) = Unit
    @Deprecated("Called by Android 9 and older") override fun onStatusChanged(p: String?, s: Int, e: Bundle?) = Unit
}
