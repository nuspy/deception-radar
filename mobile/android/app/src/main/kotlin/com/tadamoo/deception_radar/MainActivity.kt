package com.tadamoo.deception_radar

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.provider.OpenableColumns
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import java.io.File

// Tre servizi per la parte Flutter:
// - il collegamento deceptionradar://pair?engine=… con cui l'app è stata aperta (codice QR del PC);
// - la richiesta dei permessi di fotocamera e microfono, che il WebView da solo non ottiene;
// - ciò che si condivide con l'app da altre app: un link (Facebook, Instagram, YouTube…) o un video,
//   copiato nella cache perché Flutter lo possa caricare sul PC.
class MainActivity : FlutterActivity() {
    private var pending: MethodChannel.Result? = null
    private var channel: MethodChannel? = null
    private var shared: Map<String, String>? = null

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        val ch = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "argus/link")
        channel = ch
        ch.setMethodCallHandler { call, result ->
            when (call.method) {
                "initialLink" -> result.success(if (intent?.action == Intent.ACTION_VIEW) intent?.data?.toString() else null)
                "takeShared" -> {
                    result.success(shared)
                    shared = null
                }
                "requestMedia" -> {
                    val need = arrayOf(Manifest.permission.CAMERA, Manifest.permission.RECORD_AUDIO)
                        .filter { checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED }
                    if (need.isEmpty()) {
                        result.success(true)
                    } else {
                        pending = result
                        requestPermissions(need.toTypedArray(), 42)
                    }
                }
                else -> result.notImplemented()
            }
        }
        handleShare(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleShare(intent)
    }

    private fun handleShare(i: Intent?) {
        if (i?.action != Intent.ACTION_SEND) return
        val type = i.type ?: return
        // dalla voce «Lip reading» del menu Condividi: solo lettura labiale
        val mode = if (i.component?.className?.endsWith("LipReadingShare") == true) "lips" else "radar"
        if (type.startsWith("text/")) {
            val text = i.getStringExtra(Intent.EXTRA_TEXT) ?: return
            // le app mettono spesso un testo prima del link («Guarda questo reel: https://…»)
            val url = Regex("https?://\\S+").find(text)?.value ?: return
            deliver(mapOf("kind" to "url", "value" to url, "mode" to mode))
            return
        }
        val uri: Uri = (if (Build.VERSION.SDK_INT >= 33) i.getParcelableExtra(Intent.EXTRA_STREAM, Uri::class.java)
        else @Suppress("DEPRECATION") i.getParcelableExtra(Intent.EXTRA_STREAM)) ?: return
        deliver(mapOf("kind" to "copying", "value" to ""))
        Thread {
            try {
                val name = displayName(uri) ?: "shared-${System.currentTimeMillis()}.mp4"
                val dir = File(cacheDir, "shared")
                dir.mkdirs()
                dir.listFiles()?.forEach { it.delete() }
                val out = File(dir, name.replace(Regex("[^\\w.\\- ]"), "_"))
                contentResolver.openInputStream(uri)?.use { inp -> out.outputStream().use { inp.copyTo(it, 1 shl 16) } }
                runOnUiThread { deliver(mapOf("kind" to "file", "value" to out.absolutePath, "name" to out.name, "mode" to mode)) }
            } catch (e: Exception) {
                runOnUiThread { deliver(mapOf("kind" to "error", "value" to (e.message ?: "the video could not be read"))) }
            }
        }.start()
    }

    private fun displayName(uri: Uri): String? =
        contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
            if (c.moveToFirst()) c.getString(0) else null
        }

    private fun deliver(m: Map<String, String>) {
        shared = m
        channel?.invokeMethod("shared", null)
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == 42) {
            pending?.success(grantResults.all { it == PackageManager.PERMISSION_GRANTED })
            pending = null
        }
    }
}
