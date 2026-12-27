package com.cloudsaverapp

import android.content.Context
import android.net.wifi.WifiManager
import android.util.Log
import com.facebook.react.bridge.Arguments
import com.facebook.react.bridge.Promise
import com.facebook.react.bridge.ReactApplicationContext
import com.facebook.react.bridge.ReactContextBaseJavaModule
import com.facebook.react.bridge.ReadableMap
import com.facebook.react.bridge.ReactMethod
import com.facebook.react.bridge.WritableArray
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.HttpURLConnection
import java.net.InetSocketAddress
import java.net.URL
import java.util.concurrent.atomic.AtomicReference

/** F22 投屏骨架：DLNA/SSDP 局域网设备发现 + 连接状态；不推送播放直链。 */
class CastModule(reactContext: ReactApplicationContext) :
    ReactContextBaseJavaModule(reactContext) {

    override fun getName(): String = "CastModule"

    private val connected = AtomicReference<ReadableMap?>(null)

    @ReactMethod
    fun discover(timeoutMs: Int, promise: Promise) {
        Thread {
            try {
                promise.resolve(ssdpDiscover(timeoutMs.coerceIn(800, 5000)))
            } catch (e: Exception) {
                Log.w(TAG, "discover failed: ${e.message}")
                promise.reject("CAST_DISCOVER_ERR", e.message, e)
            }
        }.start()
    }

    @ReactMethod
    fun connect(device: ReadableMap?, promise: Promise) {
        if (device == null) {
            promise.reject("CAST_NO_DEVICE", "no device")
            return
        }
        val copy = Arguments.createMap().apply {
            putString("id", device.getString("id") ?: "")
            putString("name", device.getString("name") ?: "DLNA 设备")
            putString("type", device.getString("type") ?: "DLNA")
            putString("address", device.getString("address") ?: "")
            putString("meta", device.getString("meta") ?: "DLNA")
        }
        connected.set(copy)
        promise.resolve(true)
    }

    @ReactMethod
    fun disconnect(promise: Promise) {
        connected.set(null)
        promise.resolve(true)
    }

    @ReactMethod
    fun current(promise: Promise) {
        val res = Arguments.createMap()
        val dev = connected.get()
        res.putBoolean("connected", dev != null)
        if (dev != null) res.putMap("device", dev)
        promise.resolve(res)
    }

    private fun acquireMulticastLock(): WifiManager.MulticastLock? {
        return try {
            val wm = reactApplicationContext.applicationContext
                .getSystemService(Context.WIFI_SERVICE) as? WifiManager
            wm?.createMulticastLock("CloudSaverF22")?.apply {
                setReferenceCounted(false)
                acquire()
            }
        } catch (e: Exception) {
            Log.w(TAG, "multicast lock failed: ${e.message}")
            null
        }
    }

    private fun ssdpDiscover(timeoutMs: Int): WritableArray {
        val out = Arguments.createArray()
        val seen = HashSet<String>()
        val lock = acquireMulticastLock()
        var socket: DatagramSocket? = null
        try {
            socket = DatagramSocket().apply {
                reuseAddress = true
                soTimeout = 350
            }
            val msg = (
                "M-SEARCH * HTTP/1.1\r\n" +
                "HOST: 239.255.255.250:1900\r\n" +
                "MAN: \"ssdp:discover\"\r\n" +
                "MX: 1\r\n" +
                "ST: urn:schemas-upnp-org:device:MediaRenderer:1\r\n\r\n"
            ).toByteArray(Charsets.UTF_8)
            socket.send(DatagramPacket(msg, msg.size, InetSocketAddress(SSDP_HOST, SSDP_PORT)))
            val buf = ByteArray(4096)
            val deadline = System.currentTimeMillis() + timeoutMs
            while (System.currentTimeMillis() < deadline) {
                try {
                    val resp = DatagramPacket(buf, buf.size)
                    socket.receive(resp)
                    val text = resp.data.copyOfRange(resp.offset, resp.offset + resp.length)
                        .toString(Charsets.UTF_8)
                    if (!text.contains("MediaRenderer", true)) continue
                    val loc = header(text, "LOCATION") ?: continue
                    val key = loc.lowercase()
                    if (!seen.add(key)) continue
                    val info = describe(loc) ?: continue
                    val addr = resp.address?.hostAddress ?: ""
                    out.pushMap(Arguments.createMap().apply {
                        putString("id", key)
                        putString("name", info.first)
                        putString("type", "DLNA")
                        putString("address", addr)
                        putString("meta", "DLNA · $addr · ${info.second}")
                    })
                } catch (_: java.net.SocketTimeoutException) {
                    // continue until deadline
                }
            }
        } finally {
            socket?.close()
            try { lock?.release() } catch (_: Exception) {}
        }
        return out
    }

    private fun header(raw: String, name: String): String? {
        for (line in raw.lineSequence()) {
            val idx = line.indexOf(':')
            if (idx > 0 && line.substring(0, idx).trim().equals(name, true)) {
                return line.substring(idx + 1).trim()
            }
        }
        return null
    }

    private fun describe(location: String): Pair<String, String>? {
        return try {
            val conn = URL(location).openConnection() as HttpURLConnection
            conn.connectTimeout = 600
            conn.readTimeout = 600
            val xml = conn.inputStream.use { it.readBytes().toString(Charsets.UTF_8) }
            val name = Regex("<friendlyName>\\s*([^<]+?)\\s*</friendlyName>", RegexOption.IGNORE_CASE)
                .find(xml)?.groupValues?.get(1)?.trim() ?: return null
            val model = Regex("<modelName>\\s*([^<]+?)\\s*</modelName>", RegexOption.IGNORE_CASE)
                .find(xml)?.groupValues?.get(1)?.trim() ?: "MediaRenderer"
            name to model
        } catch (e: Exception) {
            Log.d(TAG, "describe $location failed: ${e.message}")
            null
        }
    }

    companion object {
        private const val TAG = "CloudSaverCast"
        private const val SSDP_HOST = "239.255.255.250"
        private const val SSDP_PORT = 1900
    }
}
