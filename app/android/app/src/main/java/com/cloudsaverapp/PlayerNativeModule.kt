package com.cloudsaverapp

import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.ComponentName
import android.content.pm.ActivityInfo
import android.content.pm.PackageManager
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.net.TrafficStats
import android.os.BatteryManager
import android.os.Build
import android.os.Process
import android.provider.Settings
import android.util.Log
import android.view.WindowManager
import com.facebook.react.bridge.Arguments
import com.facebook.react.bridge.Promise
import com.facebook.react.bridge.ReactApplicationContext
import com.facebook.react.bridge.ReactContextBaseJavaModule
import com.facebook.react.bridge.ReactMethod
import com.facebook.react.bridge.UiThreadUtil

/** Bridge exposed to JS as NativeModules.PlayerNative.
 *  F04 窗口亮度（无需 WRITE_SETTINGS 权限，仅作用于当前播放 Activity 窗口）
 *  F05 屏幕方向切换
 *  F09 设备状态：Wi-Fi/网络类型、电量/充电、本应用 UID 实时接收字节数（供 JS 计算拉流网速）
 */
class PlayerNativeModule(reactContext: ReactApplicationContext) :
    ReactContextBaseJavaModule(reactContext) {

    override fun getName(): String = "PlayerNative"

    @ReactMethod
    fun setBrightness(value: Double, promise: Promise) {
        val v = value.coerceIn(0.0, 1.0).toFloat()
        UiThreadUtil.runOnUiThread {
            try {
                val activity = currentActivity
                if (activity == null) {
                    promise.resolve(-1.0)
                    return@runOnUiThread
                }
                val params = activity.window.attributes
                params.screenBrightness = v
                activity.window.attributes = params
                promise.resolve(v.toDouble())
            } catch (e: Exception) {
                Log.w(TAG, "setBrightness failed: ${e.message}")
                promise.reject("BRIGHTNESS_ERR", e.message, e)
            }
        }
    }

    @ReactMethod
    fun resetBrightness(promise: Promise) {
        UiThreadUtil.runOnUiThread {
            try {
                val activity = currentActivity
                if (activity != null) {
                    val params = activity.window.attributes
                    params.screenBrightness = WindowManager.LayoutParams.BRIGHTNESS_OVERRIDE_NONE
                    activity.window.attributes = params
                }
                promise.resolve(true)
            } catch (e: Exception) {
                Log.w(TAG, "resetBrightness failed: ${e.message}")
                promise.resolve(false)
            }
        }
    }

    @ReactMethod
    fun getBrightness(promise: Promise) {
        UiThreadUtil.runOnUiThread {
            try {
                val activity = currentActivity
                var v = activity?.window?.attributes?.screenBrightness ?: -1f
                if (v < 0f) {
                    val sys = Settings.System.getInt(
                        reactApplicationContext.contentResolver,
                        Settings.System.SCREEN_BRIGHTNESS,
                        128,
                    )
                    v = (sys / 255f).coerceIn(0f, 1f)
                }
                promise.resolve(v.toDouble())
            } catch (e: Exception) {
                Log.w(TAG, "getBrightness failed: ${e.message}")
                promise.resolve(1.0)
            }
        }
    }

    @ReactMethod
    fun setOrientation(mode: String, promise: Promise) {
        UiThreadUtil.runOnUiThread {
            try {
                val activity = currentActivity
                if (activity == null) {
                    promise.resolve(false)
                    return@runOnUiThread
                }
                activity.requestedOrientation = when (mode) {
                    "landscape" -> ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
                    "portrait" -> ActivityInfo.SCREEN_ORIENTATION_PORTRAIT
                    else -> ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED
                }
                promise.resolve(true)
            } catch (e: Exception) {
                Log.w(TAG, "setOrientation failed: ${e.message}")
                promise.reject("ORIENTATION_ERR", e.message, e)
            }
        }
    }

    @ReactMethod
    fun isPipSupported(promise: Promise) {
        try {
            if (Build.VERSION.SDK_INT < Build.VERSION_CODES.N) {
                promise.resolve(false)
                return
            }
            val ctx = reactApplicationContext
            val feature = ctx.packageManager.hasSystemFeature(PackageManager.FEATURE_PICTURE_IN_PICTURE)
            val info = ctx.packageManager.getActivityInfo(
                ComponentName(ctx, MainActivity::class.java),
                0,
            )
            // ActivityInfo.FLAG_SUPPORTS_PICTURE_IN_PICTURE 未作为公开常量导出，与 manifest 解析保持一致取 0x400000
            val manifest = (info.flags and 0x400000) != 0
            promise.resolve(feature && manifest)
        } catch (e: Exception) {
            Log.w(TAG, "isPipSupported failed: ${e.message}")
            promise.resolve(false)
        }
    }

    @ReactMethod
    fun getDeviceStatus(promise: Promise) {
        try {
            val ctx = reactApplicationContext
            val map = Arguments.createMap()

            var wifi = false
            var network = "none"
            val cm = ctx.getSystemService(Context.CONNECTIVITY_SERVICE) as? ConnectivityManager
            if (cm != null) {
                val active = cm.activeNetwork
                val caps = if (active != null) cm.getNetworkCapabilities(active) else null
                if (caps != null) {
                    wifi = caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)
                    network = when {
                        wifi -> "wifi"
                        caps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR) -> "mobile"
                        else -> "other"
                    }
                }
            }
            map.putBoolean("wifi", wifi)
            map.putString("network", network)

            var level = -1
            var charging = false
            try {
                val filter = IntentFilter(Intent.ACTION_BATTERY_CHANGED)
                val batteryIntent =
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                        ctx.registerReceiver(null, filter, Context.RECEIVER_NOT_EXPORTED)
                    } else {
                        @Suppress("DEPRECATION")
                        ctx.registerReceiver(null, filter)
                    }
                if (batteryIntent != null) {
                    val l = batteryIntent.getIntExtra(BatteryManager.EXTRA_LEVEL, -1)
                    val scale = batteryIntent.getIntExtra(BatteryManager.EXTRA_SCALE, -1)
                    if (l >= 0 && scale > 0) {
                        level = Math.round(l * 100f / scale)
                    }
                    val status = batteryIntent.getIntExtra(BatteryManager.EXTRA_STATUS, -1)
                    charging = status == BatteryManager.BATTERY_STATUS_CHARGING ||
                        status == BatteryManager.BATTERY_STATUS_FULL
                }
            } catch (e: Exception) {
                Log.w(TAG, "battery read failed: ${e.message}")
            }
            map.putInt("batteryLevel", level)
            map.putBoolean("charging", charging)

            var rx = TrafficStats.getUidRxBytes(Process.myUid())
            if (rx < 0) {
                rx = TrafficStats.getTotalRxBytes()
            }
            if (rx < 0) {
                rx = 0
            }
            map.putDouble("rxBytes", rx.toDouble())
            promise.resolve(map)
        } catch (e: Exception) {
            Log.w(TAG, "getDeviceStatus failed: ${e.message}")
            promise.reject("DEVICE_STATUS_ERR", e.message, e)
        }
    }

    companion object {
        private const val TAG = "CloudSaverPlayerNative"
    }
}
