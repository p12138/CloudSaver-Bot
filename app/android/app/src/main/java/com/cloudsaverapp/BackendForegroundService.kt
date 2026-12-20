package com.cloudsaverapp

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder

/** Keeps the app process alive (and thus the in-process Python/WebDAV server)
 *  while the user switches to another app such as NetEase Filmly. */
class BackendForegroundService : Service() {
    companion object {
        const val CHANNEL_ID = "csw_backend"
        const val NOTIF_ID = 20261219
    }

    override fun onCreate() {
        super.onCreate()
        createChannel()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        try {
            startForegroundCompat()
        } catch (_: Exception) {
            // If foreground start is rejected, stop ourselves to avoid a bare service.
            stopSelf()
        }
        return START_STICKY
    }

    private fun createChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val nm = getSystemService(NotificationManager::class.java)
            if (nm.getNotificationChannel(CHANNEL_ID) == null) {
                val ch = NotificationChannel(
                    CHANNEL_ID,
                    "CloudSaver 本机后端",
                    NotificationManager.IMPORTANCE_LOW,
                )
                ch.description = "本机后端与 WebDAV 服务运行中"
                nm.createNotificationChannel(ch)
            }
        }
    }

    private fun startForegroundCompat() {
        val flags = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            PendingIntent.FLAG_IMMUTABLE
        } else {
            0
        }
        val pi = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java), flags,
        )
        val builder = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            Notification.Builder(this, CHANNEL_ID)
        } else {
            @Suppress("DEPRECATION")
            Notification.Builder(this)
        }
        val notification = builder
            .setSmallIcon(android.R.drawable.stat_sys_download)
            .setContentTitle("CloudSaver 本机后端运行中")
            .setContentText("WebDAV 与搜索服务保持在线，点按返回应用")
            .setContentIntent(pi)
            .setOngoing(true)
            .addAction(
                android.R.drawable.stat_sys_download,
                "打开 CloudSaver",
                PendingIntent.getActivity(this, 1, Intent(this, MainActivity::class.java), flags)
            )
            .build()
        if (Build.VERSION.SDK_INT >= 34) {
            startForeground(NOTIF_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
        } else {
            startForeground(NOTIF_ID, notification)
        }
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onDestroy() {
        try {
            stopForeground(true)
        } catch (_: Exception) {}
        super.onDestroy()
    }
}
