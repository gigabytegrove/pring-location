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
    fun missing(c: Context) = listOf(fineLocation(c), background(c), notifications(c), battery(c), fullScreen(c), install(c)).count { !it }
    fun all(c: Context) = fineLocation(c) && background(c) && notifications(c) && battery(c) && fullScreen(c) && install(c)
}
