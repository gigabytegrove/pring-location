package com.gigabytegrove.pring

import android.app.Application

class App : Application() {
    override fun onCreate() {
        super.onCreate()
        Awake.init(this); Engine.init(this)
        Notify.channels(this)
    }
}
