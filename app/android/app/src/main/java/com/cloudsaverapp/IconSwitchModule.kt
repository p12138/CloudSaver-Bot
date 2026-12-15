package com.cloudsaverapp

import android.content.ComponentName
import android.content.pm.PackageManager
import com.facebook.react.bridge.Promise
import com.facebook.react.bridge.ReactApplicationContext
import com.facebook.react.bridge.ReactContextBaseJavaModule
import com.facebook.react.bridge.ReactMethod

/** Bridge exposed to JS as NativeModules.IconSwitch.
 *  切换桌面图标：4 个 activity-alias 指向同一 MainActivity，仅一个 enabled。 */
class IconSwitchModule(reactContext: ReactApplicationContext) :
    ReactContextBaseJavaModule(reactContext) {

    override fun getName(): String = "IconSwitch"

    private fun aliasName(key: String): String? = when (key.lowercase()) {
        "flux" -> "AliasFlux"
        "aurora" -> "AliasAurora"
        "ember" -> "AliasEmber"
        "glacier" -> "AliasGlacier"
        else -> null
    }

    @ReactMethod
    fun setIcon(key: String, promise: Promise) {
        try {
            val pkg = reactApplicationContext.packageName
            val pm = reactApplicationContext.packageManager
            val target = aliasName(key)
                ?: run { promise.reject("BAD_KEY", "unknown icon key: $key"); return }
            val all = arrayOf("AliasFlux", "AliasAurora", "AliasEmber", "AliasGlacier")

            // 先启用目标别名，确保任一时刻都至少有一个 launcher 入口
            pm.setComponentEnabledSetting(
                ComponentName(pkg, "$pkg.$target"),
                PackageManager.COMPONENT_ENABLED_STATE_ENABLED,
                PackageManager.DONT_KILL_APP,
            )
            // 再禁用其余别名
            for (a in all) {
                if (a == target) continue
                pm.setComponentEnabledSetting(
                    ComponentName(pkg, "$pkg.$a"),
                    PackageManager.COMPONENT_ENABLED_STATE_DISABLED,
                    PackageManager.DONT_KILL_APP,
                )
            }
            promise.resolve(true)
        } catch (e: Exception) {
            promise.reject("ICON_ERR", e.message, e)
        }
    }
}
