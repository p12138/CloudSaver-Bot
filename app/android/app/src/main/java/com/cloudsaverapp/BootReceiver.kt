package com.cloudsaverapp

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.util.Log

/** Start the local backend on device boot / app update so WebDAV stays reachable
 *  by filmly's resource-library probe. ensureStarted() also arms the periodic
 *  probe, so a single call keeps the backend alive afterwards. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        // 用户开关门控：偏好关闭时，即使收到开机广播也不拉起服务。
        val prefs = context.applicationContext.getSharedPreferences("csw_boot", Context.MODE_PRIVATE)
        if (!prefs.getBoolean("autostart_enabled", false)) {
            Log.i("CSW-Boot", "onReceive: autostart disabled, skip")
            return
        }
        val action = intent.action ?: return
        if (action == Intent.ACTION_BOOT_COMPLETED ||
            action == "android.intent.action.QUICKBOOT_POWERON" ||
            action == "android.intent.action.MY_PACKAGE_REPLACED"
        ) {
            Log.i("CSW-Boot", "onReceive: $action")
            BackendStarter.ensureStarted(context)
        }
    }
}
