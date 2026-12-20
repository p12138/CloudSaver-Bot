package com.cloudsaverapp

import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.PowerManager
import android.provider.Settings
import android.util.Log
import com.facebook.react.bridge.Promise
import com.facebook.react.bridge.ReactApplicationContext
import com.facebook.react.bridge.ReactContextBaseJavaModule
import com.facebook.react.bridge.ReactMethod

/** Bridge exposed to JS as NativeModules.BootSetting.
 *  User-controlled boot-autostart switch for the local backend + WebDAV.
 *  - Preference "csw_boot"/"autostart_enabled" gates BootReceiver at boot.
 *  - Also enables/disables the BootReceiver component to match the switch.
 *  - MIUI blocks 3rd-party BOOT_COMPLETED unless the app is whitelisted in
 *    its own autostart manager; we deep-link there (battery-optimisation
 *    whitelist used as a best-effort "background allowed" signal). */
class BootSettingModule(reactContext: ReactApplicationContext) :
    ReactContextBaseJavaModule(reactContext) {

    override fun getName(): String = "BootSetting"

    private fun prefs() = reactApplicationContext.getSharedPreferences(PREF, Context.MODE_PRIVATE)

    @ReactMethod
    fun isEnabled(promise: Promise) {
        try {
            promise.resolve(prefs().getBoolean(KEY_ENABLED, false))
        } catch (e: Exception) {
            promise.reject("BOOT_ERR", e.message, e)
        }
    }

    @ReactMethod
    fun setEnabled(value: Boolean, promise: Promise) {
        try {
            prefs().edit().putBoolean(KEY_ENABLED, value).apply()
            val pkg = reactApplicationContext.packageName
            reactApplicationContext.packageManager.setComponentEnabledSetting(
                ComponentName(pkg, "$pkg.BootReceiver"),
                if (value) PackageManager.COMPONENT_ENABLED_STATE_ENABLED
                else PackageManager.COMPONENT_ENABLED_STATE_DISABLED,
                PackageManager.DONT_KILL_APP,
            )
            Log.i("CSW-Boot", "autostart switch -> $value")
            promise.resolve(value)
        } catch (e: Exception) {
            promise.reject("BOOT_ERR", e.message, e)
        }
    }

    /** Best-effort background-run signal: 1=ignoring battery optimisations,
     *  0=optimised (likely frozen), -1=unknown. MIUI autostart has no public API. */
    @ReactMethod
    fun isBackgroundAllowed(promise: Promise) {
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
                val pm = reactApplicationContext.getSystemService(Context.POWER_SERVICE) as PowerManager
                val ok = pm.isIgnoringBatteryOptimizations(reactApplicationContext.packageName)
                promise.resolve(if (ok) 1 else 0)
            } else {
                promise.resolve(1)
            }
        } catch (e: Exception) {
            promise.resolve(-1)
        }
    }

    /** Open MIUI autostart manager; fall back to app details. resolve true if opened. */
    @ReactMethod
    fun openAutoStartSettings(promise: Promise) {
        try {
            val pkg = reactApplicationContext.packageName
            val candidates = listOf(
                Intent("miui.intent.action.AUTOSTART_MANAGER"),
                Intent().setComponent(ComponentName(
                    "com.miui.securitycenter",
                    "com.miui.permcenter.autostart.AutoStartManagementActivity",
                )),
                Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$pkg")),
            )
            var opened = false
            for (it in candidates) {
                if (it.resolveActivity(reactApplicationContext.packageManager) != null) {
                    it.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                    reactApplicationContext.startActivity(it)
                    opened = true
                    break
                }
            }
            promise.resolve(opened)
        } catch (e: Exception) {
            promise.reject("BOOT_ERR", e.message, e)
        }
    }

    @ReactMethod
    fun openAppDetails(promise: Promise) {
        try {
            val pkg = reactApplicationContext.packageName
            val it = Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$pkg"))
            it.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            reactApplicationContext.startActivity(it)
            promise.resolve(true)
        } catch (e: Exception) {
            promise.reject("BOOT_ERR", e.message, e)
        }
    }

    companion object {
        private const val PREF = "csw_boot"
        private const val KEY_ENABLED = "autostart_enabled"
    }
}
