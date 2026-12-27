package com.cangqiong.huiyi

import android.annotation.SuppressLint
import android.app.AlertDialog
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import android.net.Uri
import android.os.Bundle
import android.util.Base64
import android.util.Log
import android.view.ViewGroup
import android.view.WindowManager
import android.webkit.JavascriptInterface
import android.webkit.JsPromptResult
import android.webkit.JsResult
import android.webkit.URLUtil
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.TextView
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.webkit.WebViewAssetLoader
import androidx.webkit.WebViewClientCompat
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileOutputStream
import java.util.concurrent.TimeUnit

/**
 * 苍穹小站 · 绘忆 —— Android 外壳。
 *
 * 内嵌 V5.0.0 前端（assets/web），用 WebView 承载，
 * 再用 AndroidBridge 补上桌面版 pywebview 的 7 个原生接口：
 * save_image / get_settings / set_title / pick_cover / pick_bg / save_chat_file / debug_log。
 */
class MainActivity : ComponentActivity() {

    companion object {
        private const val TAG = "Cangqiong"
        private const val HOST = "appassets.androidplatform.net"
        private const val START_URL = "https://appassets.androidplatform.net/assets/web/cangqiong.html"
        private const val ART_DIR = "artwork"
    }

    private lateinit var webView: WebView
    private lateinit var assetLoader: WebViewAssetLoader
    private val scope = CoroutineScope(Dispatchers.Main + Job())
    private val http: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(20, TimeUnit.SECONDS)
        .readTimeout(120, TimeUnit.SECONDS)
        .build()

    private var fileChooserCallback: ValueCallback<Array<Uri>>? = null
    private var pickCallbackId: String? = null
    private var pickKind: String = "cover"

    private val fileChooserLauncher =
        registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
            val callback = fileChooserCallback
            fileChooserCallback = null
            if (callback == null) return@registerForActivityResult
            if (result.resultCode != RESULT_OK) {
                callback.onReceiveValue(null)
                return@registerForActivityResult
            }
            val data = result.data
            val clip = data?.clipData
            val uris: Array<Uri> = when {
                clip != null -> Array(clip.itemCount) { index -> clip.getItemAt(index).uri }
                data?.data != null -> arrayOf(data.data!!)
                else -> emptyArray()
            }
            callback.onReceiveValue(if (uris.isEmpty()) null else uris)
        }

    private val imagePickerLauncher =
        registerForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
            val callbackId = pickCallbackId
            val kind = pickKind
            pickCallbackId = null
            if (callbackId == null) return@registerForActivityResult
            if (uri == null) {
                resolve(callbackId, JSONObject().put("error", "已取消").toString())
                return@registerForActivityResult
            }
            scope.launch {
                val payload = withContext(Dispatchers.IO) {
                    try {
                        val dataUrl = uriToDataUrl(uri)
                        val saved = copyArtwork(uri, kind)
                        if (kind == "bg") Prefs.bgPath = saved else Prefs.coverPath = saved
                        JSONObject().put("ok", true).put("data", dataUrl).put("path", saved).toString()
                    } catch (e: Exception) {
                        JSONObject().put("error", e.message ?: "读取图片失败").toString()
                    }
                }
                resolve(callbackId, payload)
            }
        }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        Prefs.init(this)

        // Android 15 起 targetSdk 35 会强制贴边，这里统一自己处理系统栏与输入法内边距
        WindowCompat.setDecorFitsSystemWindows(window, false)
        val controller = WindowInsetsControllerCompat(window, window.decorView)
        controller.isAppearanceLightStatusBars = false
        controller.isAppearanceLightNavigationBars = false

        window.statusBarColor = Color.parseColor("#0B1014")
        window.navigationBarColor = Color.parseColor("#0B1014")
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        window.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE)

        assetLoader = WebViewAssetLoader.Builder()
            .addPathHandler("/assets/", WebViewAssetLoader.AssetsPathHandler(this))
            .build()

        val container = FrameLayout(this)
        container.setBackgroundColor(Color.parseColor("#0B1014"))
        webView = WebView(this)
        container.addView(
            webView,
            FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
        )
        setContentView(container)

        ViewCompat.setOnApplyWindowInsetsListener(container) { view, insets ->
            val bars = insets.getInsets(
                WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout()
            )
            val ime = insets.getInsets(WindowInsetsCompat.Type.ime())
            val bottom = maxOf(bars.bottom, ime.bottom)
            view.setPadding(bars.left, bars.top, bars.right, bottom)
            WindowInsetsCompat.CONSUMED
        }

        configureWebView()
        webView.loadUrl(START_URL)
        // 兜底：页面脚本万一抛错导致 onPageFinished 没触发，也别一直黑着
        webView.postDelayed({ if (webView != null && webView.alpha < 1f) webView.alpha = 1f }, 3000L)

        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                webView.evaluateJavascript(
                    "(function(){try{return !!(window.__androidBack && window.__androidBack());}catch(e){return false;}})()"
                ) { value ->
                    if (value == "true") return@evaluateJavascript
                    if (webView.canGoBack()) webView.goBack() else finish()
                }
            }
        })
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun configureWebView() {
        val settings = webView.settings
        settings.javaScriptEnabled = true
        settings.domStorageEnabled = true
        settings.databaseEnabled = true
        settings.allowFileAccess = false
        settings.allowContentAccess = true
        settings.cacheMode = WebSettings.LOAD_DEFAULT
        settings.mixedContentMode = WebSettings.MIXED_CONTENT_ALWAYS_ALLOW
        settings.mediaPlaybackRequiresUserGesture = false
        settings.useWideViewPort = true
        settings.loadWithOverviewMode = false
        settings.setSupportZoom(false)
        settings.builtInZoomControls = false
        settings.displayZoomControls = false
        settings.javaScriptCanOpenWindowsAutomatically = false
        settings.textZoom = 100
        webView.setBackgroundColor(Color.parseColor("#0B1014"))
        webView.overScrollMode = WebView.OVER_SCROLL_NEVER
        webView.alpha = 0f
        webView.addJavascriptInterface(Bridge(), "Android")

        webView.webViewClient = object : WebViewClientCompat() {
            override fun shouldInterceptRequest(
                view: WebView,
                request: WebResourceRequest
            ): WebResourceResponse? {
                return try {
                    assetLoader.shouldInterceptRequest(request.url)
                } catch (e: Exception) {
                    null
                }
            }

            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                val uri = request.url
                val scheme = uri.scheme ?: return true
                if (scheme == "https" && uri.host == HOST) return false
                if (scheme == "http" || scheme == "https") {
                    runCatching { startActivity(Intent(Intent.ACTION_VIEW, uri)) }
                    return true
                }
                return true
            }

            override fun onPageFinished(view: WebView, url: String?) {
                super.onPageFinished(view, url)
                if (url != null && url.startsWith("https://" + HOST)) {
                    injectStoredSettings()
                    view.alpha = 1f
                }
            }
        }

        webView.webChromeClient = object : WebChromeClient() {
            override fun onProgressChanged(view: WebView?, newProgress: Int) {
                if (newProgress > 60 && view != null && view.alpha < 1f) view.alpha = 1f
            }

            override fun onShowFileChooser(
                webView: WebView?,
                callback: ValueCallback<Array<Uri>>?,
                params: FileChooserParams?
            ): Boolean {
                fileChooserCallback?.onReceiveValue(null)
                fileChooserCallback = callback
                val intent = try {
                    params?.createIntent()
                } catch (e: Exception) {
                    null
                } ?: Intent(Intent.ACTION_GET_CONTENT).apply {
                    type = "*/*"
                    addCategory(Intent.CATEGORY_OPENABLE)
                }
                return try {
                    fileChooserLauncher.launch(intent)
                    true
                } catch (e: Exception) {
                    fileChooserCallback = null
                    false
                }
            }

            override fun onJsAlert(view: WebView, url: String, message: String, result: JsResult): Boolean {
                AlertDialog.Builder(this@MainActivity)
                    .setMessage(message)
                    .setPositiveButton("确定") { _, _ -> result.confirm() }
                    .setOnCancelListener { result.cancel() }
                    .show()
                return true
            }

            override fun onJsConfirm(view: WebView, url: String, message: String, result: JsResult): Boolean {
                AlertDialog.Builder(this@MainActivity)
                    .setMessage(message)
                    .setPositiveButton("确定") { _, _ -> result.confirm() }
                    .setNegativeButton("取消") { _, _ -> result.cancel() }
                    .setOnCancelListener { result.cancel() }
                    .show()
                return true
            }

            override fun onJsPrompt(
                view: WebView,
                url: String,
                message: String,
                defaultValue: String?,
                result: JsPromptResult
            ): Boolean {
                val input = EditText(this@MainActivity).apply {
                    setText(defaultValue ?: "")
                    setSelection(text.length)
                }
                AlertDialog.Builder(this@MainActivity)
                    .setMessage(message)
                    .setView(input)
                    .setPositiveButton("确定") { _, _ -> result.confirm(input.text.toString()) }
                    .setNegativeButton("取消") { _, _ -> result.cancel() }
                    .setOnCancelListener { result.cancel() }
                    .show()
                return true
            }
        }

        webView.setDownloadListener { url, _, contentDisposition, mimetype, _ ->
            val name = if (url.startsWith("data:")) {
                "cangqiong_" + System.currentTimeMillis()
            } else {
                URLUtil.guessFileName(url, contentDisposition, mimetype)
            }
            downloadToAlbum(url, name, mimetype)
        }

        if (BuildConfig.DEBUG) {
            WebView.setWebContentsDebuggingEnabled(true)
        }
    }

    // ---------------- 原生桥 ----------------

    private inner class Bridge {

        @JavascriptInterface
        fun downloadMedia(url: String, name: String, callbackId: String) {
            scope.launch {
                val result = withContext(Dispatchers.IO) {
                    runCatching { MediaSaver.download(this@MainActivity, url, name, "") }
                }
                result.fold(
                    onSuccess = { path ->
                        toast("已保存到相册：\n" + path)
                        resolve(callbackId, JSONObject().put("ok", true).put("path", path).toString())
                    },
                    onFailure = { error ->
                        toast("保存失败：" + (error.message ?: ""))
                        resolve(
                            callbackId,
                            JSONObject().put("ok", false).put("error", error.message ?: "保存失败").toString()
                        )
                    }
                )
            }
        }

        @JavascriptInterface
        fun saveChatFile(name: String, base64Data: String, callbackId: String) {
            scope.launch {
                val payload = withContext(Dispatchers.IO) {
                    try {
                        var raw = base64Data
                        val comma = raw.indexOf(',')
                        if (raw.startsWith("data:") && comma > 0) raw = raw.substring(comma + 1)
                        val bytes = Base64.decode(raw, Base64.DEFAULT)
                        // MIME：优先看文件扩展名，其次嗅探字节（本地 ComfyUI 成品常叫 cangqiong_comfy_*.png）
                        var mime = MediaSaver.guessMime(name, "")
                        if (mime == "application/octet-stream" || mime.isBlank()) {
                            mime = when {
                                bytes.size >= 8 && bytes[0] == 0x89.toByte() && bytes[1] == 0x50.toByte() -> "image/png"
                                bytes.size >= 3 && bytes[0] == 0xFF.toByte() && bytes[1] == 0xD8.toByte() -> "image/jpeg"
                                bytes.size >= 12 && bytes[0] == 0x52.toByte() && bytes[8] == 0x57.toByte() -> "image/webp"
                                else -> "image/png"
                            }
                        }
                        val path = MediaSaver.saveBytes(this@MainActivity, bytes, name, mime)
                        JSONObject().put("ok", true).put("path", path).toString()
                    } catch (e: Exception) {
                        JSONObject().put("ok", false).put("error", e.message ?: "保存失败").toString()
                    }
                }
                val result = runCatching { JSONObject(payload) }.getOrNull()
                if (result != null && result.optBoolean("ok", false)) {
                    toast("已保存：" + result.optString("path"))
                } else if (result != null) {
                    toast("保存失败：" + result.optString("error"))
                }
                resolve(callbackId, payload)
            }
        }

        @JavascriptInterface
        fun getSettings(callbackId: String) {
            val json = JSONObject()
            json.put("title", Prefs.title.ifBlank { Prefs.DEFAULT_TITLE })
            json.put("hasBg", Prefs.bgPath.isNotBlank())
            json.put("hasCover", Prefs.coverPath.isNotBlank())
            resolve(callbackId, json.toString())
        }

        @JavascriptInterface
        fun setTitle(title: String, callbackId: String) {
            Prefs.title = title.trim()
            resolve(callbackId, JSONObject().put("ok", true).toString())
        }

        @JavascriptInterface
        fun pickImage(kind: String, callbackId: String) {
            runOnUiThread {
                pickCallbackId?.let { resolve(it, JSONObject().put("error", "已取消").toString()) }
                pickKind = if (kind == "bg") "bg" else "cover"
                pickCallbackId = callbackId
                try {
                    imagePickerLauncher.launch(
                        PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)
                    )
                } catch (e: Exception) {
                    pickCallbackId = null
                    resolve(callbackId, JSONObject().put("error", "无法打开相册").toString())
                }
            }
        }

        @JavascriptInterface
        fun debugLog(message: String) {
            Log.d(TAG, message)
        }

        @JavascriptInterface
        fun openImage(url: String) {
            runOnUiThread { showImagePreview(url) }
        }

        @JavascriptInterface
        fun downloadUrl(url: String, name: String) {
            downloadToAlbum(url, name, "")
        }

        @JavascriptInterface
        fun toastMessage(message: String) {
            runOnUiThread { toast(message) }
        }
    }

    private fun resolve(callbackId: String?, payload: String) {
        if (callbackId.isNullOrBlank()) return
        runOnUiThread {
            val js = "window.__bridgeResolve(" + JSONObject.quote(callbackId) + "," + JSONObject.quote(payload) + ")"
            if (webView != null) webView.evaluateJavascript(js, null)
        }
    }

    private fun toast(message: String) {
        Toast.makeText(this, message, Toast.LENGTH_LONG).show()
    }

    private fun downloadToAlbum(url: String, name: String, mimetype: String) {
        scope.launch {
            val result = withContext(Dispatchers.IO) {
                runCatching {
                    if (url.startsWith("data:")) {
                        val comma = url.indexOf(",")
                        val header = url.substring(0, maxOf(comma, 0))
                        val bytes = Base64.decode(url.substring(comma + 1), Base64.DEFAULT)
                        var mime = MediaSaver.guessMime(name, mimetype)
                        if (mime == "application/octet-stream" && header.startsWith("data:image/")) {
                            mime = header.removePrefix("data:").substringBefore(';').ifBlank { "image/png" }
                        }
                        MediaSaver.saveBytes(this@MainActivity, bytes, name, mime)
                    } else {
                        MediaSaver.download(this@MainActivity, url, name, mimetype)
                    }
                }
            }
            result.fold(
                onSuccess = { toast("已保存：\n" + it) },
                onFailure = { toast("保存失败：" + (it.message ?: "")) }
            )
        }
    }

    private fun showImagePreview(url: String) {
        val imageView = ImageView(this).apply {
            adjustViewBounds = true
            scaleType = ImageView.ScaleType.FIT_CENTER
            setBackgroundColor(Color.parseColor("#0B1014"))
            setPadding(8, 8, 8, 8)
        }
        val dialog = AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_NoActionBar)
            .setView(imageView)
            .setPositiveButton("保存", null)
            .setNegativeButton("关闭", null)
            .create()
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                downloadToAlbum(url, MediaSaver.decodeFileName(url), "")
            }
        }
        dialog.show()
        dialog.window?.setLayout(
            ViewGroup.LayoutParams.MATCH_PARENT,
            ViewGroup.LayoutParams.WRAP_CONTENT
        )
        scope.launch {
            val bitmap = withContext(Dispatchers.IO) {
                runCatching {
                    val response = http.newCall(Request.Builder().url(url).build()).execute()
                    response.use { resp ->
                        if (!resp.isSuccessful) null
                        else BitmapFactory.decodeStream(resp.body?.byteStream())
                    }
                }.getOrNull()
            }
            if (bitmap != null) {
                imageView.setImageBitmap(bitmap)
            } else {
                imageView.setImageResource(android.R.drawable.ic_menu_report_image)
            }
        }
    }

    // ---------------- 自定义封面 / 背景 ----------------

    private fun injectStoredSettings() {
        val title = Prefs.title.ifBlank { "" }
        val bg = readArtDataUrl(Prefs.bgPath)
        val cover = readArtDataUrl(Prefs.coverPath)
        val js = "window.__applyNativeSettings && window.__applyNativeSettings(" +
            JSONObject.quote(title) + "," +
            JSONObject.quote(bg) + "," +
            JSONObject.quote(cover) + ");" +
            "(window.__androidEnsureServer && window.__androidEnsureServer());"
        webView.evaluateJavascript(js, null)
    }

    private fun readArtDataUrl(path: String): String {
        if (path.isBlank()) return ""
        return try {
            val file = File(path)
            if (!file.exists()) return ""
            val bytes = file.readBytes()
            "data:image/jpeg;base64," + Base64.encodeToString(bytes, Base64.NO_WRAP)
        } catch (e: Exception) {
            ""
        }
    }

    private fun uriToDataUrl(uri: Uri): String {
        var bitmap = decodeSampled(uri, 1600) ?: throw IllegalStateException("无法读取图片")
        if (bitmap.width > 1600 || bitmap.height > 1600) {
            val scale = 1600f / maxOf(bitmap.width, bitmap.height)
            val scaled = Bitmap.createScaledBitmap(
                bitmap,
                (bitmap.width * scale).toInt().coerceAtLeast(1),
                (bitmap.height * scale).toInt().coerceAtLeast(1),
                true
            )
            if (scaled != bitmap) bitmap.recycle()
            bitmap = scaled
        }
        val out = ByteArrayOutputStream()
        bitmap.compress(Bitmap.CompressFormat.JPEG, 90, out)
        bitmap.recycle()
        return "data:image/jpeg;base64," + Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP)
    }

    private fun copyArtwork(uri: Uri, kind: String): String {
        val bitmap = decodeSampled(uri, 1920) ?: throw IllegalStateException("无法读取图片")
        val dir = File(filesDir, ART_DIR)
        if (!dir.exists()) dir.mkdirs()
        val base = if (kind == "bg") "bg" else "cover"
        val target = File(dir, base + "_" + System.currentTimeMillis() + ".jpg")
        FileOutputStream(target).use { bitmap.compress(Bitmap.CompressFormat.JPEG, 92, it) }
        bitmap.recycle()
        dir.listFiles()?.filter { it.name != target.name && it.name.startsWith(base + "_") }
            ?.forEach { it.delete() }
        return target.absolutePath
    }

    private fun decodeSampled(uri: Uri, maxSide: Int): Bitmap? {
        val options = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, options) }
        if (options.outWidth <= 0 || options.outHeight <= 0) return null
        var sample = 1
        while (options.outWidth / (sample * 2) > maxSide || options.outHeight / (sample * 2) > maxSide) {
            sample *= 2
        }
        val decodeOptions = BitmapFactory.Options().apply { inSampleSize = sample }
        return contentResolver.openInputStream(uri)?.use {
            BitmapFactory.decodeStream(it, null, decodeOptions)
        }
    }

    override fun onPause() {
        webView.onPause()
        super.onPause()
    }

    override fun onResume() {
        super.onResume()
        webView.onResume()
    }

    override fun onDestroy() {
        webView.removeJavascriptInterface("Android")
        webView.destroy()
        super.onDestroy()
    }
}
