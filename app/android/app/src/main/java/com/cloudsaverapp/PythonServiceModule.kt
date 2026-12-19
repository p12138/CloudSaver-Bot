package com.cloudsaverapp

import android.content.Intent
import android.os.Build
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import com.facebook.react.bridge.Promise
import com.facebook.react.bridge.ReactApplicationContext
import com.facebook.react.bridge.ReactContextBaseJavaModule
import com.facebook.react.bridge.ReactMethod

/** Bridge exposed to JS as NativeModules.PythonService. */
class PythonServiceModule(reactContext: ReactApplicationContext) :
    ReactContextBaseJavaModule(reactContext) {

    override fun getName(): String = "PythonService"

    private fun module(): com.chaquo.python.PyObject {
        if (!Python.isStarted()) {
            Python.start(AndroidPlatform(reactApplicationContext.applicationContext))
        }
        return Python.getInstance().getModule("csw_bootstrap")
    }

    private fun call(name: String, vararg args: Any): String {
        val result = module().callAttr(name, *args)
        return result?.toString() ?: ""
    }

    @ReactMethod
    fun probe(promise: Promise) {
        try {
            promise.resolve(call("probe"))
        } catch (e: Exception) {
            promise.reject("PY_ERR", e.message, e)
        }
    }

    @ReactMethod
    fun start(host: String, port: Int, token: String, promise: Promise) {
        try {
            // Pass the app-private writable directory so the Python backend can persist
            // config/accounts/state without needing storage permissions. token is used
            // as the invite code for the registration endpoint.
            val filesDir = reactApplicationContext.filesDir.absolutePath
            val r = call("start", host, port, filesDir, token)
            // Backend up -> keep the process in foreground so MIUI won't freeze it
            // when the user switches to another app (e.g. Filmly WebDAV playback).
            if (r.startsWith("started") || r == "already-running") {
                try {
                    val svc = Intent(reactApplicationContext, BackendForegroundService::class.java)
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                        reactApplicationContext.startForegroundService(svc)
                    } else {
                        reactApplicationContext.startService(svc)
                    }
                } catch (_: Exception) {
                    // Foreground start failure must not break the backend itself.
                }
            }
            promise.resolve(r)
        } catch (e: Exception) {
            promise.reject("PY_ERR", e.message, e)
        }
    }

    @ReactMethod
    fun stop(promise: Promise) {
        try {
            val r = call("stop")
            try {
                reactApplicationContext.stopService(Intent(reactApplicationContext, BackendForegroundService::class.java))
            } catch (_: Exception) {}
            promise.resolve(r)
        } catch (e: Exception) {
            promise.reject("PY_ERR", e.message, e)
        }
    }

    @ReactMethod
    fun status(promise: Promise) {
        try {
            promise.resolve(call("status"))
        } catch (e: Exception) {
            promise.reject("PY_ERR", e.message, e)
        }
    }
}
