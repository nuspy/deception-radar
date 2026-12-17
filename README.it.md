# Deception Radar · motore Argus

**Video e voce, analizzati insieme.** Deception Radar osserva una persona che parla — rete del volto,
sguardo, ammiccamenti, espressioni e micro-espressioni, testa e mani, altezza e qualità della voce,
ritmo del parlato — e misura ogni segnale rispetto alla **linea di base di quella persona**. Le
affermazioni che se ne scostano si segnalano, ognuna con i suoi motivi, su una console che mostra
l'analisi dal vivo.

[English](README.md)

> **This analysis must not be considered evidence.** It is only a generic indication of points of
> attention highlighted by an automated system, meant solely as suggestions of what to look at during
> a human review. Individual communication traits are subjective and not universal: they cannot be the
> same for everyone, and this system must be considered unreliable.

L'avviso è sempre visibile: nell'app, nella pagina HTML e in ogni fotogramma dei video esportati.

![La pagina iniziale: file, video online, webcam, finestra di un'app, telefono, riunioni](docs/images/home.png)

## Cosa fa

- **Sorgenti**: un file video, un link (YouTube, post e reel di Facebook, Instagram, TikTok, X…), la
  webcam del PC dal vivo, **la finestra di qualunque app con il suo solo audio** (Teams, Zoom,
  WhatsApp, Viber, Meet nel browser…), il telefono (app Android: telecamera per il PC, analisi sul
  telefono, oppure condivisione di un link o di un video verso il PC), un'estensione del browser per
  le riunioni web, Zoom Realtime Media Streams e bot per le riunioni.
- **Console**: il video con la rete del volto e il mirino; la scheda di stato (`ARGUS IS ANALYSING…`,
  `ATTENTION RAISED`, `VERDICT LOCKED · LIE 87%`); l'affermazione; le righe dei segnali; il cerchio del
  radar con la rete del volto, che diventa rossa man mano che i tratti si avvicinano alla menzogna e
  azzurro elettrico sui tratti di chi dice il vero; l'onda della voce con l'indice nel tempo.
- **Uscite** (da una sessione chiusa): video affiancato; pagina HTML autosufficiente con video e
  trascrizione, frasi segnalate in rosso, un clic riporta il video a pochi secondi prima e apre la
  spiegazione dettagliata; video degli spezzoni con un cartello e lo spezzone per ogni frase segnalata.
- **Persone**: profili che raccolgono i video di una persona, la sua linea di base tra i video e,
  quando hai valutato abbastanza frasi, pesi personali dei segnali.

## Come lavora Argus

| Parte | Cosa |
|---|---|
| Volto | MediaPipe Face Landmarker (478 punti, 52 coefficienti, posa); persone riconosciute tra le inquadrature con SFace; gli stacchi chiudono le tracce dei volti |
| Segnali del volto | sguardo distolto o fisso, ammiccamenti (frequenza, soppressione, rimbalzo), micro-espressioni sotto 0,5 s, labbra serrate, sopracciglia, asimmetria, sorriso senza occhi, testa rigida, cenni in contrasto con sì/no, mano al volto, battito dal colore della pelle (sperimentale) |
| Voce | Silero VAD, altezza e intensità, jitter, shimmer, HNR (Praat), parlanti con WavLM; il soggetto è la voce che muove le labbra del soggetto |
| Parole | Whisper con i tempi delle parole: ritmo (pause, esitazioni, velocità, tempo di risposta) e confini delle frasi |
| Fusione | punteggio trasparente a pesi (`radar/assets/signals.json`), curva logistica → indice; profilo di controllo → **LIE**, profilo d'improvvisazione → **FABRICATED** |

Regole dell'analisi:

- **L'indice viene solo da voce ed espressioni.** Analisi delle parole, contraddizioni e plausibilità
  del contenuto sono note grigie *not in index*. Le notizie trovate in rete sono un rimando neutro
  («See also: other reports disagree · 3 sources»), mai un verdetto.
- **Affermazioni intere**: i frammenti che Whisper divide a metà frase («… dalle lavastoviglie. Per
  riparare l'hardware militare, perché …») si riuniscono in un'affermazione sola.
- **Chi parla**: il volto conta solo se chi parla è inquadrato e, con più volti, se è chiaramente lui
  a muovere le labbra; altrimenti la frase si giudica dalla voce (*VOICE ONLY*). Gli altri volti hanno
  un'etichetta con l'emozione visibile (dubbio, incredulità, rabbia, gioia…), mai nell'indice.
- **Contesto** di ogni frase — testo letto, discorso preparato, comizio, attacco, risposta, domanda
  inattesa, conversazione — con la sua linea di base, i suoi pesi e la sua sensibilità (`contexts` in
  `signals.json`). La lettura o la recitazione appiattiscono la scala verso il centro, che quindi si
  allarga attorno al punteggio abituale della persona. Il contesto si può scegliere a mano.
- **Fughe**: l'indice scorre anche su finestre di 3 secondi, confrontate con finestre della stessa
  persona; un picco che dura almeno due finestre diventa il verdetto della frase («Leak at 0:51–0:54»).
- **Linea di base**: per i file, l'intero video della persona, per contesto, costruita prima di
  giudicare qualunque frase; dal vivo cresce frase dopo frase.

## Requisiti

- **Windows 10 o 11** (la cattura di finestre e audio delle app esiste solo su Windows; analisi di file,
  link e webcam usano librerie multipiattaforma ma sono provate solo su Windows).
- **Scheda NVIDIA** consigliata (Whisper large-v3 lavora sulla GPU; sulla CPU è lento).
- **Python 3.10–3.12** (sviluppato con 3.10), **Node.js 20+**, **FFmpeg** nel PATH, **Git**.
- **Microsoft Edge** (i video esportati si disegnano con Edge).
- Facoltativi: **.NET 8** (cattura dell'audio delle app; una copia compilata è nella release),
  **Flutter** (per compilare l'app del telefono; l'APK è nella release).

## Installazione

```powershell
git clone https://github.com/nuspy/deception-radar
cd deception-radar
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 1. Prima PyTorch adatto alla scheda video (https://pytorch.org/get-started/locally/), per esempio:
pip install torch --index-url https://download.pytorch.org/whl/cu128

# 2. Deception Radar e le sue dipendenze
pip install -e .
pip install --no-deps silero-vad

# 3. Modelli: volto, mani, identità del volto, Whisper large-v3 e small (circa 3,5 GB in tutto)
python tools/download_models.py

# 4. Interfaccia, pagina HTML e pagina del telefono
cd ui
npm ci
npm run build
npx vite build --config vite.mobile.config.ts
cd ..
```

Cattura dell'audio delle app (per analizzare una finestra di Teams, Zoom o WhatsApp con il suo audio):
scompatta `audiocap-win-x64.zip` dell'[ultima release](https://github.com/nuspy/deception-radar/releases/latest)
in `connectors/audiocap/bin/` (serve il runtime .NET 8), oppure compilala:

```powershell
dotnet publish connectors\audiocap -c Release -o connectors\audiocap\bin
```

## Uso

```powershell
python -m radar serve --open          # http://127.0.0.1:7340
```

1. **Who is it?** Scegli il profilo di una persona, oppure lascia *Unknown person*.
2. Scegli la sorgente: trascina un video, incolla un link, avvia la webcam, scegli la finestra di
   un'app, abbina il telefono.
3. Guarda la console. Le prime frasi costruiscono la linea di base; i verdetti si chiudono a fine frase.
4. **Evidence index**: ogni frase con i suoi segnali (valore misurato, linea di base, peso), il
   replay, il tuo giudizio e le note, e cinque cursori 0–100 per la tua percezione (veritiera,
   menzogna consapevole, inventata, poco convinta, non informata). Le tue valutazioni addestrano il
   profilo della persona.
5. **Verify & export**: video affiancato, pagina HTML, video degli spezzoni; facoltativi la plausibilità
   del contenuto e le altre notizie (serve una strada LLM, sotto).

Riga di comando:

```powershell
python -m radar analyze <file o link> [--name "..."]
python -m radar export <sessione> video|html|clips
python -m radar plausibility <sessione>
python -m radar factcheck <sessione> [--all] [--claims 3,7]
```

Le sessioni stanno in `sessions/`; le impostazioni in `%LOCALAPPDATA%\deception-radar\`.

### Siti che chiedono l'accesso

Instagram e i post privati di Facebook richiedono un browser connesso: **Settings → Video links** →
scegli il browser in cui sei connesso (Firefox va meglio; Edge e Chrome vanno chiusi mentre Argus
legge la sessione). La sessione si legge solo per scaricare il video che indichi, sul tuo PC.

### Telefono

Installa l'APK della [release](https://github.com/nuspy/deception-radar/releases/latest) (oppure
compilalo: `powershell -File tools\build_mobile.ps1`). Inquadra il codice di abbinamento nella pagina
iniziale sul PC. Poi: manda la telecamera del telefono al PC, analizza sul telefono con **Argus Lite**,
oppure manda al PC un video del telefono o un link. L'app compare nel menu **Condividi** di Android:
condividi un reel o un post da Facebook, Instagram, YouTube, TikTok, oppure un video dalla galleria o
da WhatsApp, e si apre l'analisi del PC. Telefono e PC devono raggiungersi (stessa Wi-Fi, oppure una
VPN come Tailscale). Il codice per iPhone c'è ma va compilato su un Mac.

### Estensione del browser (riunioni web)

Scompatta `deception-radar-extension.zip` della release, oppure usa `connectors/extension`, e caricala
in Chrome o Edge (*Estensioni → Modalità sviluppatore → Carica estensione non pacchettizzata*). In Meet,
Teams, Zoom web, Webex, Jitsi o Whereby scegli un partecipante: il radar si apre nel pannello laterale.

### Lettura labiale (facoltativa)

Modelli di ricerca di terze parti leggono le labbra di ogni volto: **Auto-AVSR** per l'inglese (circa 19
parole su 100 sbagliate sul loro banco di prova) e i modelli **KAIST** per italiano, spagnolo, francese e
portoghese (circa 46–58 su 100). Le loro licenze permettono solo ricerca, studio personale e uso non
commerciale, quindi non fanno parte di questo repository: **li scarica l'app dai loro autori** (GitHub,
lo Space Hugging Face dell'autore, il Dropbox degli autori) dopo che ne accetti i termini, nella pagina
**Lip reading** → *Download the lip reading models*. Oppure da riga di comando:

```powershell
python tools/install_lipreading.py --accept-terms --lang en,it,es,fr,pt
```

Poi, in **Verify & export → Read lips** (oppure `python -m radar lipread <sessione>`), quattro usi, tutti
fuori indice:

- **Labbra e voce**: cosa dicono le labbra accanto a cosa si è sentito, e una nota dove non coincidono
  molto più del solito per quel video (doppiaggio, montaggio, un'altra persona che parla).
- **Chi parla**: con più volti, il volto le cui labbra dicono le parole sentite; solo quello conta per la frase.
- **Fuori microfono**: le altre persone inquadrate che muovono le labbra senza essere sentite: le loro
  parole come sottotitolo sopra il volto.
- **Senza audio**: dove le labbra del soggetto si muovono e non si è sentito nulla, le parole diventano
  un'affermazione segnata *lip-read*, giudicata dal volto.

La pagina **Lip reading** legge una persona su tutto il video (o un intervallo), tratto per tratto,
accanto al video, con sottotitoli (.srt) e testo da scaricare.

**Lettura labiale da sola**, senza il rilevatore di menzogne: nella pagina **Lip reading** scegli un
video o incolla un link. Si tracciano solo i volti, si riconosce la lingua dall'audio e si leggono le
labbra della persona più presente; le altre si scelgono dopo. Niente analisi della voce, niente
verdetti. Sul telefono la scheda **Lip reading** registra con la fotocamera, prende un video dalla
galleria o un link, e il PC lo legge; da qualunque app, condividi un video o un post con **Lip reading**.

### LLM (facoltativi)

Senza LLM il radar funziona per intero (l'indice non ne usa mai). In **Settings → Routing** ogni
funzione — spiegazione dal vivo, linguaggio, contraddizioni, spiegazione dettagliata, affermazioni
verificabili, confronto con altre notizie, plausibilità del contenuto, secondo parere — va
**direttamente** a un fornitore di [llmswitch](https://github.com/nuspy/llmswitch) (`/llm`) o **tramite
un agente** (A2A o API in stile OpenAI). `RADAR_NO_LLM=1` spegne ogni chiamata agli LLM.

## Prove

```powershell
pip install -e .[test]
python -m pytest                              # parti del motore
python e2e/run_gui_tests.py --no-llm          # l'app vera, comandata dalla sua interfaccia
```

Le prove dalla GUI avviano l'app, agiscono sui comandi veri, verificano le chiamate arrivate al motore e
aprono una pagina di revisione con le schermate. Servono spezzoni tuoi in `testdata/` (`clip60.mp4`, un
minuto di una persona che parla, e `fake_cam.y4m` / `fake_mic.wav` per la webcam finta).

## Struttura

```
radar/        motore (engine.py), sorgenti (ingest/), volto (video/), voce (audio/), parole (text/),
              fusione (fusion/), strade LLM (llm/), altre notizie (factcheck/), uscite (export/),
              connettori (connectors/), persone (profiles.py), server (server/)
ui/           interfaccia (React), pagina HTML (src/report), renderer delle esportazioni (src/export),
              pagina del telefono e Argus Lite (src/mobile, src/lite)
mobile/       app Flutter
connectors/   estensione del browser, audiocap (C#, cattura audio per processo)
tools/        download dei modelli, compilazione dell'app, strumenti per le sessioni
e2e/, tests/  prove
```

## Limiti, detti chiaramente

- La ricerca sull'inganno dal comportamento trova segnali deboli e poco trasferibili tra persone e
  situazioni. Nessun numero mostrato è una probabilità misurata.
- Chi legge un testo preparato o è allenato a parlare in pubblico mostra pochi segni anche quando il
  contenuto è falso; il radar allarga la scala per loro, e con essa anche i suoi errori.
- Le micro-espressioni a 25–30 fotogrammi al secondo e il battito da video compresso sono solo indicativi.

## Licenza

[Deception Radar Community and Commercial License](LICENSE): gratuita per le persone e per le
organizzazioni sotto i 10 milioni di dollari di fatturato annuo; oltre, e per offrire l'analisi come
servizio ospitato, serve una licenza commerciale. Le componenti di terze parti mantengono le loro
licenze ([THIRD_PARTY_LICENSES](THIRD_PARTY_LICENSES)).

© 2026 Andrea Taini
