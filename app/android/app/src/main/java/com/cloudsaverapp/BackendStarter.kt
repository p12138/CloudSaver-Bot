package com.cloudsaverapp

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.SystemClock
import android.util.Log
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform

/** Headless backend bootstrap for boot receiver / periodic keep-alive / JS start.
 *  Deliberately does NOT depend on ReactContext: at boot time React Native is not
 *  initialised yet. Uses application Context + Chaquopy directly. All keep-alive
 *  work is funnelled through here so there is one source of truth. */
object BackendStarter {
    private const val TAG = "CSW-Boot"
    private const val HOST = "0.0.0.0"
    private const val PORT = 8790
    private const val ALARM_REQ = 9001
    private const val INTERVAL_MS = 5 * 60 * 1000L

    /** Full entry: start backend (empty token) + foreground service + periodic probe.
     *  Used by BootReceiver / KeepAliveReceiver, which have no real token. */
    @JvmStatic
    fun ensureStarted(context: Context) {
        val app = context.applicationContext
        startBackend(app, "", forceWebdav = true)
        keepAliveOnly(app)
    }

    /** Backend already started by JS with its real token: attach foreground
     *  service + periodic probe only. */
    @JvmStatic
    fun keepAliveOnly(context: Context) {
        val app = context.applicationContext
        startForeground(app)
        schedule(app)
    }

    @JvmStatic
    fun cancelKeepAlive(context: Context) {
        try {
            val app = context.applicationContext
            val am = app.getSystemService(Context.ALARM_SERVICE) as AlarmManager
            am.cancel(pendingIntent(app))
            Log.i(TAG, "keepalive alarm cancelled")
        } catch (e: Exception) {
            Log.w(TAG, "cancelKeepAlive failed: ${e.message}")
        }
    }

    private fun startBackend(app: Context, token: String, forceWebdav: Boolean = false) {
        try {
            if (!Python.isStarted()) Python.start(AndroidPlatform(app))
            val py = Python.getInstance().getModule("csw_bootstrap")
            val r = py.callAttr("start", HOST, PORT, app.filesDir.absolutePath, token, forceWebdav)?.toString() ?: ""
            Log.i(TAG, "backend start: $r")
        } catch (e: Exception) {
            Log.w(TAG, "backend start failed: ${e.message}")
        }
    }

    private fun startForeground(app: Context) {
        try {
            val svc = Intent(app, BackendForegroundService::class.java)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                app.startForegroundService(svc)
            } else {
                app.startService(svc)
            }
        } catch (e: Exception) {
            Log.w(TAG, "foreground failed: ${e.message}")
        }
    }

    private fun schedule(app: Context) {
        try {
            val am = app.getSystemService(Context.ALARM_SERVICE) as AlarmManager
            am.setInexactRepeating(
                AlarmManager.ELAPSED_REALTIME_WAKEUP,
                SystemClock.elapsedRealtime() + INTERVAL_MS,
                INTERVAL_MS,
                pendingIntent(app)
            )
            Log.i(TAG, "keepalive alarm scheduled")
        } catch (e: Exception) {
            Log.w(TAG, "schedule failed: ${e.message}")
        }
    }

    private fun pendingIntent(app: Context): PendingIntent {
        val flags = PendingIntent.FLAG_UPDATE_CURRENT or
            (if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) PendingIntent.FLAG_IMMUTABLE else 0)
        return PendingIntent.getBroadcast(app, ALARM_REQ, Intent(app, KeepAliveReceiver::class.java), flags)
    }
}
