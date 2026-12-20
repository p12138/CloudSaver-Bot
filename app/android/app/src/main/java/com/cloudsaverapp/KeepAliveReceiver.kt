package com.cloudsaverapp

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/** Periodic keep-alive: restart backend + foreground service if they died. */
class KeepAliveReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        BackendStarter.ensureStarted(context)
    }
}
