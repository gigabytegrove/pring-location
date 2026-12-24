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
    fun canText(c: Context) = c.packageManager.hasSystemFeature(PackageManager.FEATURE_TELEPHONY)
    /** Has the person switched the sharing notification off? Only they can; Android doesn't let an app do it. */
    fun quiet(c: Context) = c.getSystemService(NotificationManager::class.java).getNotificationChannel(Notify.TRACKING)?.importance == NotificationManager.IMPORTANCE_NONE

    /** Each thing on the setup list, and whether it is done. Features that someone turned off in Settings leave the list. */
    private fun list(c: Context) = listOfNotNull(fineLocation(c), background(c), notifications(c), battery(c), fullScreen(c), install(c),
        if (Engine.store.sms && canText(c)) Texting.allowed(c) else null, if (Engine.store.nav) Navigation.allowed(c) else null, if (Engine.store.hideNote) quiet(c) else null)
    fun total(c: Context) = list(c).size
    fun missing(c: Context) = list(c).count { !it }
    fun all(c: Context) = missing(c) == 0
}
