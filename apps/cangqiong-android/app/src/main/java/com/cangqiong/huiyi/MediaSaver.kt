package com.cangqiong.huiyi

import android.content.ContentValues
import android.content.Context
import android.media.MediaScannerConnection
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.File
import java.io.FileOutputStream
import java.net.URLDecoder
import java.util.concurrent.TimeUnit

/** 把网络文件存进系统相册 / 下载目录。 */
object MediaSaver {

    private val client: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(20, TimeUnit.SECONDS)
        .readTimeout(180, TimeUnit.SECONDS)
        .build()

    fun download(context: Context, url: String, displayName: String, mimeHint: String): String {
        val request = Request.Builder().url(url).build()
        client.newCall(request).execute().use { resp ->
            if (!resp.isSuccessful) throw IllegalStateException("HTTP " + resp.code)
            val body = resp.body ?: throw IllegalStateException("空响应")
            val bytes = body.bytes()
            val mime = guessMime(displayName, body.contentType()?.toString() ?: mimeHint)
            return saveBytes(context, bytes, displayName, mime)
        }
    }

    fun guessMime(name: String, fallback: String): String {
        val lower = name.lowercase()
        val guessed = when {
            lower.endsWith(".png") -> "image/png"
            lower.endsWith(".jpg") || lower.endsWith(".jpeg") -> "image/jpeg"
            lower.endsWith(".webp") -> "image/webp"
            lower.endsWith(".gif") -> "image/gif"
            lower.endsWith(".mp4") -> "video/mp4"
            lower.endsWith(".webm") -> "video/webm"
            lower.endsWith(".mp3") -> "audio/mpeg"
            lower.endsWith(".wav") -> "audio/wav"
            lower.endsWith(".flac") -> "audio/flac"
            lower.endsWith(".m4a") -> "audio/mp4"
            lower.endsWith(".txt") -> "text/plain"
            lower.endsWith(".zip") -> "application/zip"
            lower.endsWith(".pdf") -> "application/pdf"
            else -> ""
        }
        return if (guessed.isNotEmpty()) guessed else fallback.ifBlank { "application/octet-stream" }
    }

    fun safeName(raw: String): String {
        var name = raw.trim()
        if (name.isEmpty()) name = "cangqiong_" + System.currentTimeMillis()
        name = name.replace(Regex("""[\\/:*?"<>|]"""), "_")
        return name.take(120)
    }

    fun saveBytes(context: Context, bytes: ByteArray, displayName: String, mime: String): String {
        val name = safeName(displayName)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            val isVideo = mime.startsWith("video/")
            val isAudio = mime.startsWith("audio/")
            val isImage = mime.startsWith("image/")
            val collection = when {
                isVideo -> MediaStore.Video.Media.EXTERNAL_CONTENT_URI
                isAudio -> MediaStore.Audio.Media.EXTERNAL_CONTENT_URI
                isImage -> MediaStore.Images.Media.EXTERNAL_CONTENT_URI
                else -> MediaStore.Downloads.EXTERNAL_CONTENT_URI
            }
            val folder = when {
                isVideo -> Environment.DIRECTORY_MOVIES
                isAudio -> Environment.DIRECTORY_MUSIC
                isImage -> Environment.DIRECTORY_PICTURES
                else -> Environment.DIRECTORY_DOWNLOADS
            } + "/苍穹小站"
            val values = ContentValues().apply {
                put(MediaStore.MediaColumns.DISPLAY_NAME, name)
                put(MediaStore.MediaColumns.MIME_TYPE, mime)
                put(MediaStore.MediaColumns.RELATIVE_PATH, folder)
                put(MediaStore.MediaColumns.IS_PENDING, 1)
            }
            val uri = context.contentResolver.insert(collection, values)
                ?: throw IllegalStateException("无法写入系统目录")
            context.contentResolver.openOutputStream(uri)?.use { it.write(bytes) }
            val done = ContentValues().apply { put(MediaStore.MediaColumns.IS_PENDING, 0) }
            context.contentResolver.update(uri, done, null, null)
            return folder + "/" + name
        }

        @Suppress("DEPRECATION")
        val base = when {
            mime.startsWith("video/") -> Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_MOVIES)
            mime.startsWith("audio/") -> Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_MUSIC)
            mime.startsWith("image/") -> Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_PICTURES)
            else -> Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS)
        }
        val dir = File(base, "苍穹小站")
        if (!dir.exists()) dir.mkdirs()
        var out = File(dir, name)
        var index = 1
        while (out.exists()) {
            out = File(dir, index.toString() + "_" + name)
            index++
        }
        FileOutputStream(out).use { it.write(bytes) }
        MediaScannerConnection.scanFile(context, arrayOf(out.absolutePath), arrayOf(mime), null)
        return out.absolutePath
    }

    fun decodeFileName(url: String): String {
        val clean = url.substringBefore("?")
        val last = clean.substringAfterLast("/")
        return runCatching { URLDecoder.decode(last, "UTF-8") }.getOrDefault(last)
    }
}
