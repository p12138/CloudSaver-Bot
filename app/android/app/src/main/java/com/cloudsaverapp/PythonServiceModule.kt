package com.cloudsaverapp

import android.content.Intent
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
            // Backend up -> attach foreground service + periodic probe so MIUI
            // won't freeze the in-process server while Filmly is in front.
            if (r.startsWith("started") || r == "already-running") {
                BackendStarter.keepAliveOnly(reactApplicationContext)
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
                BackendStarter.cancelKeepAlive(reactApplicationContext)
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
