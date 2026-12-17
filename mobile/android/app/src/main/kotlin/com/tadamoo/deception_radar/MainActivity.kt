package com.tadamoo.deception_radar

import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

// Il collegamento deceptionradar://pair?engine=… con cui l'app è stata aperta (codice QR del PC).
class MainActivity : FlutterActivity() {
    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "argus/link").setMethodCallHandler { call, result ->
            if (call.method == "initialLink") result.success(intent?.data?.toString()) else result.notImplemented()
        }
    }
}
