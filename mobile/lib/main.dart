// Deception Radar per telefono: un guscio sottile intorno alla pagina mobile del radar.
//
// - La pagina (ui/dist-mobile, copiata in assets/web) è servita da un piccolo server su
//   127.0.0.1: per il WebView è un contesto sicuro, quindi fotocamera e microfono funzionano.
// - Modalità «telecamera per il PC»: la pagina manda il flusso ad Argus sul PC con WebRTC.
// - Modalità «Argus Lite»: la pagina analizza sul telefono (MediaPipe per il web); le parole
//   arrivano dal riconoscimento vocale del telefono, attraverso questo guscio.
// - Abbinamento: si inquadra il codice QR mostrato dal radar sul PC.
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:mobile_scanner/mobile_scanner.dart';
import 'package:speech_to_text/speech_recognition_result.dart';
import 'package:speech_to_text/speech_to_text.dart';
import 'package:webview_flutter/webview_flutter.dart';
import 'package:webview_flutter_android/webview_flutter_android.dart';
import 'package:webview_flutter_wkwebview/webview_flutter_wkwebview.dart';

const _ink = Color(0xFF07131F);
const _cyan = Color(0xFF5CD6F0);

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  SystemChrome.setSystemUIOverlayStyle(const SystemUiOverlayStyle(
    statusBarColor: _ink,
    systemNavigationBarColor: _ink,
    statusBarIconBrightness: Brightness.light,
  ));
  runApp(const RadarApp());
}

class RadarApp extends StatelessWidget {
  const RadarApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Deception Radar',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        brightness: Brightness.dark,
        scaffoldBackgroundColor: _ink,
        colorScheme: const ColorScheme.dark(primary: _cyan, surface: _ink),
      ),
      home: const RadarHome(),
    );
  }
}

/// Serve i file della pagina mobile dagli asset dell'app.
class LocalServer {
  HttpServer? _server;
  int get port => _server?.port ?? 0;

  static const _types = {
    'html': 'text/html; charset=utf-8',
    'js': 'text/javascript',
    'mjs': 'text/javascript',
    'css': 'text/css',
    'wasm': 'application/wasm',
    'json': 'application/json',
    'woff': 'font/woff',
    'woff2': 'font/woff2',
    'task': 'application/octet-stream',
    'png': 'image/png',
    'svg': 'image/svg+xml',
  };

  Future<void> start() async {
    _server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    _server!.listen((req) async {
      var path = Uri.decodeComponent(req.uri.path);
      if (path == '/' || path.isEmpty) path = '/mobile.html';
      try {
        final data = await rootBundle.load('assets/web$path');
        final ext = path.split('.').last.toLowerCase();
        req.response.headers.contentType = ContentType.parse(_types[ext] ?? 'application/octet-stream');
        req.response.headers.set('Cache-Control', 'no-cache');
        req.response.add(data.buffer.asUint8List(data.offsetInBytes, data.lengthInBytes));
      } catch (_) {
        req.response.statusCode = HttpStatus.notFound;
      }
      await req.response.close();
    });
  }
}

class RadarHome extends StatefulWidget {
  const RadarHome({super.key});

  @override
  State<RadarHome> createState() => _RadarHomeState();
}

class _RadarHomeState extends State<RadarHome> {
  static const _link = MethodChannel('argus/link');
  final _server = LocalServer();
  final _speech = SpeechToText();
  WebViewController? _web;
  bool _listening = false;
  bool _speechReady = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _boot();
  }

  Future<void> _boot() async {
    try {
      // fotocamera e microfono: su Android li chiede l'attività nativa, su iOS il WebView al primo uso
      try {
        await _link.invokeMethod<bool>('requestMedia');
      } catch (_) {}
      await _server.start();
      final params = WebViewPlatform.instance is WebKitWebViewPlatform
          ? WebKitWebViewControllerCreationParams(
              allowsInlineMediaPlayback: true, mediaTypesRequiringUserAction: const <PlaybackMediaTypes>{})
          : const PlatformWebViewControllerCreationParams();
      final c = WebViewController.fromPlatformCreationParams(
        params,
        onPermissionRequest: (request) => request.grant(),
      );
      await c.setJavaScriptMode(JavaScriptMode.unrestricted);
      await c.setBackgroundColor(_ink);
      await c.addJavaScriptChannel('ArgusNative', onMessageReceived: (m) => _onMessage(m.message));
      await c.setNavigationDelegate(NavigationDelegate(onPageFinished: (_) => _injectBridge()));
      if (c.platform is AndroidWebViewController) {
        final a = c.platform as AndroidWebViewController;
        await a.setMediaPlaybackRequiresUserGesture(false);
      }
      var url = 'http://127.0.0.1:${_server.port}/mobile.html';
      final engine = await _initialEngine();
      if (engine != null) url += '?engine=${Uri.encodeComponent(engine)}';
      await c.loadRequest(Uri.parse(url));
      setState(() => _web = c);
    } catch (e) {
      setState(() => _error = '$e');
    }
  }

  /// Aperta da un codice QR letto con la fotocamera di sistema (deceptionradar://pair?engine=…).
  Future<String?> _initialEngine() async {
    try {
      final s = await _link.invokeMethod<String>('initialLink');
      return s == null ? null : _engineFrom(s);
    } catch (_) {
      return null;
    }
  }

  String? _engineFrom(String raw) {
    final u = Uri.tryParse(raw);
    if (u == null) return null;
    if (u.scheme == 'deceptionradar') return u.queryParameters['engine'];
    if (u.scheme == 'http' || u.scheme == 'https') return '${u.scheme}://${u.host}:${u.port}';
    return null;
  }

  Future<void> _injectBridge() async {
    await _web?.runJavaScript('''
      window.argusSpeechStart = () => ArgusNative.postMessage(JSON.stringify({type: "speechStart"}));
      window.argusSpeechStop = () => ArgusNative.postMessage(JSON.stringify({type: "speechStop"}));
    ''');
  }

  Future<void> _onMessage(String raw) async {
    final m = jsonDecode(raw) as Map<String, dynamic>;
    switch (m['type']) {
      case 'scan':
        final code = await Navigator.of(context).push<String>(MaterialPageRoute(builder: (_) => const ScanPage()));
        final engine = code == null ? null : _engineFrom(code);
        if (engine != null) await _web?.runJavaScript('window.argusPaired(${jsonEncode(engine)})');
        break;
      case 'speechStart':
        await _startSpeech();
        break;
      case 'speechStop':
        _listening = false;
        await _speech.stop();
        break;
    }
  }

  Future<void> _startSpeech() async {
    _listening = true;
    if (!_speechReady) {
      _speechReady = await _speech.initialize(onStatus: (s) {
        // il riconoscitore si ferma dopo ogni silenzio: si riparte finché l'analisi è attiva
        if ((s == 'done' || s == 'notListening') && _listening) {
          Future.delayed(const Duration(milliseconds: 250), _listen);
        }
      }, onError: (_) {
        if (_listening) Future.delayed(const Duration(milliseconds: 600), _listen);
      });
    }
    if (_speechReady) await _listen();
  }

  Future<void> _listen() async {
    if (!_listening || _speech.isListening) return;
    await _speech.listen(
      onResult: _onSpeech,
      listenOptions: SpeechListenOptions(partialResults: true, cancelOnError: false, listenMode: ListenMode.dictation),
      pauseFor: const Duration(seconds: 3),
      listenFor: const Duration(minutes: 10),
    );
  }

  void _onSpeech(SpeechRecognitionResult r) {
    final fn = r.finalResult ? 'final' : 'partial';
    _web?.runJavaScript('window.argusSpeech && window.argusSpeech.$fn(${jsonEncode(r.recognizedWords)})');
  }

  @override
  Widget build(BuildContext context) {
    if (_error != null) {
      return Scaffold(body: SafeArea(child: Padding(padding: const EdgeInsets.all(16), child: Text(_error!))));
    }
    if (_web == null) {
      return const Scaffold(body: Center(child: CircularProgressIndicator(color: _cyan)));
    }
    return Scaffold(body: SafeArea(child: WebViewWidget(controller: _web!)));
  }
}

class ScanPage extends StatefulWidget {
  const ScanPage({super.key});

  @override
  State<ScanPage> createState() => _ScanPageState();
}

class _ScanPageState extends State<ScanPage> {
  bool _done = false;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Scan the code on the PC'), backgroundColor: _ink),
      body: MobileScanner(onDetect: (capture) {
        if (_done) return;
        final v = capture.barcodes.isNotEmpty ? capture.barcodes.first.rawValue : null;
        if (v != null && (v.startsWith('deceptionradar://') || v.startsWith('http'))) {
          _done = true;
          Navigator.of(context).pop(v);
        }
      }),
    );
  }
}
