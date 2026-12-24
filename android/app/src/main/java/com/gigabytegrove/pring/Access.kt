package com.gigabytegrove.pring

import android.Manifest
import android.app.NotificationManager
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.os.PowerManager
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat

/** What Android has allowed so far. */
object Access {
    private fun has(c: Context, p: String) = ContextCompat.checkSelfPermission(c, p) == PackageManager.PERMISSION_GRANTED
    fun fineLocation(c: Context) = has(c, Manifest.permission.ACCESS_FINE_LOCATION)
    fun background(c: Context) = Build.VERSION.SDK_INT < 29 || has(c, Manifest.permission.ACCESS_BACKGROUND_LOCATION)
    fun notifications(c: Context) = NotificationManagerCompat.from(c).areNotificationsEnabled()
    fun battery(c: Context) = c.getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(c.packageName)
    fun fullScreen(c: Context) = Build.VERSION.SDK_INT < 34 || c.getSystemService(NotificationManager::class.java).canUseFullScreenIntent()
    fun install(c: Context) = c.packageManager.canRequestPackageInstalls()
    /** Has the person switched the sharing notification off? Only they can; Android doesn't let an app do it. */
    fun quiet(c: Context) = c.getSystemService(NotificationManager::class.java).getNotificationChannel(Notify.TRACKING)?.importance == NotificationManager.IMPORTANCE_NONE

    /** What sharing, pings, calls for help and staying up to date can't work without, in the order it is asked. Everything else is optional and asked for only when it is used. */
    enum class Step { LOCATION, NOTIFY, ALWAYS, BATTERY, SCREEN, UPDATE }
    fun done(c: Context, s: Step) = when (s) { Step.LOCATION -> fineLocation(c); Step.NOTIFY -> notifications(c); Step.ALWAYS -> background(c); Step.BATTERY -> battery(c); Step.SCREEN -> fullScreen(c); Step.UPDATE -> install(c) }
    fun next(c: Context) = Step.entries.firstOrNull { !done(c, it) }
    fun missing(c: Context) = Step.entries.count { !done(c, it) }
    fun all(c: Context) = missing(c) == 0
}
