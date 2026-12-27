package com.cloudsaverapp

import android.app.Application
import com.facebook.react.PackageList
import com.facebook.react.ReactApplication
import com.facebook.react.ReactHost
import com.facebook.react.ReactNativeHost
import com.facebook.react.ReactPackage
import com.facebook.react.defaults.DefaultNewArchitectureEntryPoint.load
import com.facebook.react.defaults.DefaultReactHost.getDefaultReactHost
import com.facebook.react.defaults.DefaultReactNativeHost
import com.facebook.soloader.SoLoader

class MainApplication : Application(), ReactApplication {

  override val reactNativeHost: ReactNativeHost =
      object : DefaultReactNativeHost(this) {
        override fun getPackages(): List<ReactPackage> =
            PackageList(this).packages.apply {
              // CloudSaver backend service running inside the app process.
              add(PythonServicePackage())
              // 桌面图标切换（activity-alias 启用/禁用）
              add(IconSwitchPackage())
              // 低延迟触感反馈（系统 performHapticFeedback）
              add(HapticsPackage())
              // 在线更新（系统下载 + 安装器）
              add(UpdatePackage())
              // 开机自启开关：本机后端 + WebDAV 随开机一起拉起
              add(BootSettingPackage())
              // 播放器原生能力：窗口亮度 / 屏幕方向 / F09 设备状态（Wi-Fi·电量·流量）
              add(PlayerNativePackage())
              // F22 投屏骨架：DLNA/SSDP 设备发现与连接状态
              add(CastPackage())
            }

        override fun getJSMainModuleName(): String = "index"

        override fun getUseDeveloperSupport(): Boolean = BuildConfig.DEBUG

        override val isNewArchEnabled: Boolean = BuildConfig.IS_NEW_ARCHITECTURE_ENABLED
        override val isHermesEnabled: Boolean = BuildConfig.IS_HERMES_ENABLED
      }

  override val reactHost: ReactHost
    get() = getDefaultReactHost(applicationContext, reactNativeHost)

  override fun onCreate() {
    super.onCreate()
    SoLoader.init(this, false)
    if (BuildConfig.IS_NEW_ARCHITECTURE_ENABLED) {
      // If you opted-in for the New Architecture, we load the native entry point for this app.
      load()
    }
  }
}
