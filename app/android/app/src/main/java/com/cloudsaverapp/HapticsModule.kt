package com.cloudsaverapp

import android.content.Context
import android.os.Build
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager
import android.util.Log
import android.view.HapticFeedbackConstants
import com.facebook.react.bridge.ReactApplicationContext
import com.facebook.react.bridge.ReactContextBaseJavaModule
import com.facebook.react.bridge.ReactMethod
import com.facebook.react.bridge.UiThreadUtil

/** 原生轻触震动：优先 View.performHapticFeedback 系统触感通道（低延迟、跟随系统触感设置）；
 *  若系统通道返回 false 则回退到 VibrationEffect 短震，保证一定有反馈。 */
class HapticsModule(reactContext: ReactApplicationContext) :
    ReactContextBaseJavaModule(reactContext) {

    override fun getName(): String = "Haptics"

    @ReactMethod
    fun tick(kind: String) {
        UiThreadUtil.runOnUiThread {
            val activity = currentActivity
            if (activity == null) {
                Log.w(TAG, "tick $kind skipped: no activity")
                return@runOnUiThread
            }
            val view = activity.window?.decorView
            val c = when (kind) {
                "light" -> HapticFeedbackConstants.CLOCK_TICK
                "medium" ->
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) HapticFeedbackConstants.CONTEXT_CLICK
                    else HapticFeedbackConstants.KEYBOARD_TAP
                else ->
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) HapticFeedbackConstants.CONFIRM
                    else HapticFeedbackConstants.LONG_PRESS
            }
            val ok = view?.performHapticFeedback(c) ?: false
            Log.d(TAG, "tick kind=$kind ok=$ok")
            if (!ok) {
                fallbackVibrate(when (kind) {
                    "light" -> 6L
                    "medium" -> 10L
                    else -> 14L
                })
            }
        }
    }

    private fun fallbackVibrate(ms: Long) {
        try {
            val ctx = reactApplicationContext
            val v: Vibrator? = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                (ctx.getSystemService(Context.VIBRATOR_MANAGER_SERVICE) as? VibratorManager)?.defaultVibrator
            } else {
                @Suppress("DEPRECATION")
                ctx.getSystemService(Context.VIBRATOR_SERVICE) as? Vibrator
            }
            if (v == null) return
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                v.vibrate(VibrationEffect.createOneShot(ms, VibrationEffect.DEFAULT_AMPLITUDE))
            } else {
                @Suppress("DEPRECATION") v.vibrate(ms)
            }
        } catch (e: Exception) {
            Log.w(TAG, "fallback vibrate failed: ${e.message}")
        }
    }

    companion object {
        private const val TAG = "CloudSaverHaptic"
    }
}
