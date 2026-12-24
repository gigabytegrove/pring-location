package com.gigabytegrove.pring

import android.app.Application

class App : Application() {
    override fun onCreate() {
        super.onCreate()
        Engine.init(this)
        Notify.channels(this)
    }
}
