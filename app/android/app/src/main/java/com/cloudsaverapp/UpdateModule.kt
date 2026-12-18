package com.cloudsaverapp

import android.app.DownloadManager
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.util.Log
import androidx.core.content.FileProvider
import com.facebook.react.bridge.Promise
import com.facebook.react.bridge.ReactApplicationContext
import com.facebook.react.bridge.ReactContextBaseJavaModule
import com.facebook.react.bridge.ReactMethod
import java.io.File

/** 在线更新原生模块：系统 DownloadManager 下载 APK + FileProvider 调起系统安装器。 */
class UpdateModule(reactContext: ReactApplicationContext) :
    ReactContextBaseJavaModule(reactContext) {

    override fun getName(): String = "AppUpdater"

    /** 启动下载，返回 downloadId（字符串）。文件落到公共 Download 目录。 */
    @ReactMethod
    fun startDownload(url: String, fileName: String, promise: Promise) {
        try {
            val ctx = reactApplicationContext
            val safeName = fileName.ifBlank { "CloudSaver-update.apk" }
            val dm = ctx.getSystemService(Context.DOWNLOAD_SERVICE) as DownloadManager
            // 删除旧的同名下载文件，避免重复安装旧包
            val oldFile = File(Environment.getExternalStoragePublicDirectory(
                Environment.DIRECTORY_DOWNLOADS), safeName)
            if (oldFile.exists()) oldFile.delete()
            val request = DownloadManager.Request(Uri.parse(url))
                .setTitle("CloudSaver 更新")
                .setDescription("正在下载新版本…")
                .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
                .setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, safeName)
                .setAllowedOverMetered(true)
                .setAllowedOverRoaming(true)
            val id = dm.enqueue(request)
            promise.resolve(id.toString())
        } catch (e: Exception) {
            Log.e(TAG, "startDownload failed: ${e.message}")
            promise.reject("DOWNLOAD_FAIL", e.message)
        }
    }

    /** 查询下载进度：state=downloading/done/failed/pending；done 附 localPath。 */
    @ReactMethod
    fun queryDownload(id: String, promise: Promise) {
        try {
            val ctx = reactApplicationContext
            val dm = ctx.getSystemService(Context.DOWNLOAD_SERVICE) as DownloadManager
            val cursor = dm.query(DownloadManager.Query().setFilterById(id.toLong()))
            if (cursor == null) {
                promise.reject("QUERY_FAIL", "下载任务不存在")
                return
            }
            cursor.use { c ->
                if (!c.moveToFirst()) {
                    promise.reject("QUERY_FAIL", "下载任务不存在")
                    return
                }
                val status = c.getInt(c.getColumnIndexOrThrow(DownloadManager.COLUMN_STATUS))
                val bytes = c.getLong(c.getColumnIndexOrThrow(DownloadManager.COLUMN_BYTES_DOWNLOADED_SO_FAR))
                val total = c.getLong(c.getColumnIndexOrThrow(DownloadManager.COLUMN_TOTAL_SIZE_BYTES))
                val progress = if (total > 0) (bytes * 100 / total).toInt().coerceIn(0, 100) else 0
                val state = when (status) {
                    DownloadManager.STATUS_SUCCESSFUL -> "done"
                    DownloadManager.STATUS_FAILED -> "failed"
                    DownloadManager.STATUS_RUNNING -> "downloading"
                    DownloadManager.STATUS_PENDING, DownloadManager.STATUS_PAUSED -> "pending"
                    else -> "pending"
                }
                val result = com.facebook.react.bridge.Arguments.createMap()
                result.putString("state", state)
                result.putInt("progress", progress)
                if (status == DownloadManager.STATUS_SUCCESSFUL) {
                    val uri = dm.getUriForDownloadedFile(id.toLong())
                    result.putString("localPath", uri?.toString() ?: "")
                }
                if (status == DownloadManager.STATUS_FAILED) {
                    val reason = c.getInt(c.getColumnIndexOrThrow(DownloadManager.COLUMN_REASON))
                    result.putString("message", "下载失败（code=$reason）")
                }
                promise.resolve(result)
            }
        } catch (e: Exception) {
            Log.e(TAG, "queryDownload failed: ${e.message}")
            promise.reject("QUERY_FAIL", e.message)
        }
    }

    /** 调起系统安装器。path 是 DownloadManager 返回的 content:// URI 或绝对路径。 */
    @ReactMethod
    fun installApk(path: String, promise: Promise) {
        try {
            val ctx = reactApplicationContext
            val uri: Uri = if (path.startsWith("content://")) {
                Uri.parse(path)
            } else {
                val file = File(path)
                if (!file.exists()) throw RuntimeException("APK 文件不存在：$path")
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.N) {
                    FileProvider.getUriForFile(ctx, "${ctx.packageName}.fileprovider", file)
                } else {
                    Uri.fromFile(file)
                }
            }
            val intent = Intent(Intent.ACTION_VIEW).apply {
                setDataAndType(uri, "application/vnd.android.package-archive")
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            ctx.startActivity(intent)
            promise.resolve(true)
        } catch (e: Exception) {
            Log.e(TAG, "installApk failed: ${e.message}")
            promise.reject("INSTALL_FAIL", e.message)
        }
    }

    companion object {
        private const val TAG = "CloudSaverUpdater"
    }
}
