# Deception Radar per telefono

Guscio Flutter intorno alla pagina mobile del radar (`ui/src/mobile`, compilata in `ui/dist-mobile`).

- La pagina è servita dall'app stessa su `127.0.0.1`: per il WebView è un contesto sicuro, quindi
  fotocamera e microfono funzionano senza https.
- **Stream to Argus**: la fotocamera del telefono manda video e audio al motore sul PC (WebRTC);
  sullo schermo la console compatta del motore.
- **Argus Lite**: analisi sul telefono, senza PC. Volto con MediaPipe per il web (incluso nell'app,
  funziona offline), voce in WebAudio, parole dal riconoscimento vocale del telefono (`speech_to_text`),
  stessa fusione e stessi pesi del motore (`radar/assets/signals.json`). A fine analisi la
  registrazione si può mandare al PC per l'analisi completa.
- **Abbinamento**: «Scan the code on the PC» legge il codice QR della pagina iniziale del radar
  (`deceptionradar://pair?engine=…`). Il codice letto con la fotocamera di sistema apre l'app già
  abbinata (Android). In alternativa si scrive l'indirizzo, per esempio quello Tailscale del PC.

## Compilare

```powershell
powershell -File tools\build_mobile.ps1          # pagina mobile + APK di release (firmato con la chiave di debug)
adb install -r mobile\build\app\outputs\flutter-apk\app-release.apk
```

iOS: il progetto è pronto (permessi in `ios/Runner/Info.plist`, schema `deceptionradar`), ma si
compila solo su un Mac con Xcode (`flutter build ios`).
