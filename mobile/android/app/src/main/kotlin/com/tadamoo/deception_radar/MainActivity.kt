package com.tadamoo.deception_radar

import android.Manifest
import android.content.pm.PackageManager
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

// Due servizi per la parte Flutter:
// - il collegamento deceptionradar://pair?engine=… con cui l'app è stata aperta (codice QR del PC);
// - la richiesta dei permessi di fotocamera e microfono, che il WebView da solo non ottiene.
class MainActivity : FlutterActivity() {
    private var pending: MethodChannel.Result? = null

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "argus/link").setMethodCallHandler { call, result ->
            when (call.method) {
                "initialLink" -> result.success(intent?.data?.toString())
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
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == 42) {
            pending?.success(grantResults.all { it == PackageManager.PERMISSION_GRANTED })
            pending = null
        }
    }
}
