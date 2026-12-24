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

## L'app, funzione per funzione

Ogni immagine qui sotto è uno screenshot reale dell'app (scattato dai test GUI in `e2e/`), uno per funzione.

### Sorgenti e console

**File video o link** — trascini un video o incolli un link; la console mostra il video con la rete del
volto, il cerchio del radar, le righe dei segnali e le schede dei verdetti, dal vivo.
![Console di analisi](docs/images/console.png)

**Frase segnalata nel replay** — il video si ferma su una frase segnalata: rete rossa sul volto e nel
cerchio, barre rosse nell'onda della voce, il verdetto e i motivi sotto.
![Frase segnalata](docs/images/flagged.png)

**Indice delle prove** — ogni frase con i suoi segnali (valore misurato, linea di base, peso), il replay da
pochi secondi prima della frase, il tuo giudizio e una nota.
![Indice delle prove](docs/images/evidence.png)

**Trascrizione** — le frasi segnalate in rosso; un clic porta il video a pochi secondi prima della frase.
![Trascrizione](docs/images/transcript.png)

**Processi** — le fasi dell'analisi e i modelli in esecuzione sulla sessione.
![Processi](docs/images/processes.png)

**Webcam dal vivo** — la telecamera del PC analizzata dal vivo: la rete segue il volto, i verdetti
appaiono mentre parli.
![Webcam dal vivo](docs/images/live-webcam.png)

**Qualunque finestra di app con il suo audio** — una finestra di Teams, Zoom, WhatsApp o di una chiamata
nel browser scelta dall'elenco; si analizza solo l'audio di quella finestra.
![Finestra di app](docs/images/app-window.png)

**Argus Lite sul telefono** — la stessa analisi calcolata sul telefono stesso, con i verdetti sul
dispositivo.
![Argus Lite](docs/images/argus-lite.png)

**Telefono: manda un link o un video al PC** — dalla pagina del telefono (o dal menu Condividi di Android)
un link o un video vanno al PC e l'analisi si apre sul telefono.
![Link dal telefono](docs/images/phone-link.png)
![Caricamento dal telefono](docs/images/phone-upload.png)

**Estensione del browser** — in Meet, Teams, Zoom web o Webex, scegli un partecipante: il radar si apre
nel pannello laterale accanto alla chiamata.
![Estensione del browser](docs/images/extension.png)

### Uscite (da una sessione chiusa)

**Pagina HTML autosufficiente** — il video con la trascrizione, frasi segnalate in rosso; un clic riporta
il video a pochi secondi prima e apre la spiegazione dettagliata.
![Pagina HTML](docs/images/report-html.png)

**Video affiancato** — originale a sinistra, analisi a destra, avviso in ogni fotogramma.
![Video affiancato](docs/images/side-by-side.jpg)

**Video degli spezzoni** — un cartello e uno spezzone per ogni frase segnalata, pronti da condividere.
![Spezzoni](docs/images/clips.jpg)

### Giudizio, persone e contesto

**Cursori di valutazione umana** — cinque cursori 0–100 per frase (vero, menzogna conscia, inventato, non
convinto, non informato); le tue valutazioni allenano il profilo della persona.
![Cursori umani](docs/images/human-sliders.png)

**Persone e profili** — i video di una persona, la sua linea di base tra i video e i pesi personali dei
segnali quando hai valutato abbastanza frasi.
![Persone](docs/images/people.png)

**Contesto scelto a mano** — ogni frase può essere marcata *testo letto*, *discorso preparato*, …; la
frase viene ricalcolata con i pesi e la sensibilità di quel contesto.
![Contesto](docs/images/context.png)

**Plausibilità del contenuto** — una ruta LLM valuta la plausibilità di ogni frase; grigia, marcata
*not in index*.
![Plausibilità del contenuto](docs/images/plausibility.png)

**Altre notizie** — le notizie pubbliche sulle stesse frasi sono raccolte come rimando neutro («See
also: …»); non cambiano mai l'indice.
![Altre notizie](docs/images/factcheck.png)

### Impostazioni

**Impostazioni** — soglie (livello del verdetto), lingua, opzioni di cattura ed esportazione.
![Impostazioni](docs/images/settings.png)

**Routing degli LLM** — ogni funzione (spiegazione, indizi di linguaggio, contraddizioni, plausibilità,
seconda opinione…) va direttamente a un provider di llmswitch o attraverso un agente (A2A, stile OpenAI).
![Routing degli LLM](docs/images/routing.png)

### Lettura labiale (facoltativa)

**Leggere le labbra in una sessione** — i quattro usi (labbra contro voce, chi parla, fuori dal microfono,
senza audio) dentro la sessione; tutti marcati *not in index*.
![Lettura labiale in una sessione](docs/images/lipread-session.png)

**Pagina di lettura labiale** — una persona letta su tutto il video, a tratti, accanto al video, con
sottotitoli scaricabili.
![Pagina di lettura labiale](docs/images/lipread-page.png)

**Solo lettura labiale** — un video o un link senza analisi di inganno: si tracciano solo i volti e si
leggono le labbra di chi resta più a lungo inquadrato.
![Solo lettura labiale](docs/images/lipread-only.png)

**Lettura labiale sul telefono** — la scheda del telefono registra, prende un video dalla galleria o un
link; il PC lo legge e il risultato si apre sul telefono.
![Scheda lettura labiale](docs/images/phone-lipread-tab.png)
![Risultato lettura labiale](docs/images/phone-lipread-result.png)

**Download dei modelli** — i modelli di ricerca (Auto-AVSR, KAIST) vengono dai loro autori, con i loro
termini.
![Modelli di lettura labiale](docs/images/lipread-download.png)

### Strumenti OSINT

**Dashboard e menu Strumenti** — gli strumenti di verifica stanno accanto al radar; ogni strumento dà uno
stato, i segnali, le risultanze, una ricostruzione 3D e le stesse uscite.
![Dashboard](docs/images/dashboard.png)
![Menu strumenti](docs/images/tools-menu.png)

**Pagine strappate** — strisce o coriandoli rimessi insieme; blocchi le coppie che si leggono bene e
risolve il resto, in 2D e in una vista 3D da mucchio a pagina.
![Pagine strappate](docs/images/shred.png)

**Dove e quando** — suoni, ronzio di rete e aeromobili sentiti insieme sono separati e riproducibili;
posizione e ora d'inizio vengono dai voli di tutto il mondo (adsb.lol) o dalle tue tracce, con ombre,
sole, meteo registrato e le tue osservazioni.
![Dove e quando](docs/images/where-when.png)

**Ipotesi di posizione da un modello** — un modello di visione propone luoghi con pro e contro, domande
per te, e fa da solo le ricerche sulla mappa.
![Ipotesi di posizione](docs/images/hypotheses.png)

**Posizione e ora dagli aeromobili** — tre sorvoli e un'ora del giorno nota (o sei senza indizi) risolvono
la posizione in tutto il mondo; ogni aeromobile si può ascoltare da solo.
![Posizione dagli aeromobili](docs/images/aircraft.png)

**Luogo da ciò che mostra la foto** — la scena è segmentata e cercata su OpenStreetMap (àncora più
caratteristiche e distanze approssimative), i candidati hanno una vista prevista, e quattro punti marcati
danno la posizione della fotocamera e il piano.
![Luogo dalla foto](docs/images/scene.png)

**Ritagli di oggetti e indizi nominati** — SAM2 ritaglia ogni oggetto con pulsanti per cercarlo su Yandex o
Google Lens; catene, linee, marchi e nomi di vie sono cercati su OpenStreetMap e classificati.
![Ritagli e indizi](docs/images/cutouts.png)

**Indagine automatica e confronto a livello di strada** — un modello testuale sceglie cosa cercare; i tuoi
screenshot di strada (Street View, Mapillary) sono confrontati punto per punto con i candidati.
![Indagine automatica](docs/images/auto-investigate.png)

**Metadati** — dispositivo, ora, luogo e software che una foto o un video dichiarano, con il punto sul
globo.
![Metadati](docs/images/metadata.png)

**Provenienza dell'immagine** — fotogrammi chiave per i motori di ricerca inversa (volti sfocati),
riscontri con il materiale su questo PC, differenze tra le versioni.
![Provenienza dell'immagine](docs/images/provenance.png)

**Forensics dei media** — rumore, livello di errore, aree copiate unite da linee, spettro, rilevatori
neurali facoltativi.
![Forensics dei media](docs/images/forensics.png)

**Cartelli e targhe** — cartelli e targhe letti e confermati tra i fotogrammi, con riquadri che li seguono
nei video esportati.
![Cartelli e targhe](docs/images/signs.png)

**Riscontro facciale** — le tue foto di riferimento sono trovate nei tuoi video; gli altri volti sono solo
contati.
![Riscontro facciale](docs/images/faces.png)

**Scritture danneggiate** — testo sbiadito, macchiato, bruciato o sfocato: versioni migliorate e letture,
congetture del modello facoltative tra [parentesi quadre].
![Scritture danneggiate](docs/images/damaged.png)

**Traiettoria della penna** — un video di una mano che scrive: si segue la punta della penna, si disegna la
traiettoria, si dividono i tratti a ogni sollevamento e si indovinano le lettere per forma confrontandole con
i caratteri di un font, con scene 3D della traiettoria e della mano.

**Dita su tastiera** — un video di un dito su una tastiera del telefono: i battiti, la griglia riconosciuta
solo dai punti dei battiti e le lettere indovinate contro QWERTY.

**Suoni da tastiera** — i click dei tasti sentiti in una registrazione: quanti, quanto in fretta, dove si
spezzano le parole. Le lettere stesse non si possono ricostruire dal solo suono.

**Linguaggio del corpo** — postura, gesti, autocontatti e immobilità dallo scheletro del corpo, con ipotesi
marcate sul pensiero che se ne può trarre.

**Micro-espressioni** — espressioni involontarie brevi (<500 ms) che l'occhio nudo non vede: timeline e
scena 3D.

**Stress della voce** — jitter, shimmer, HNR, riempitivi e pause rispetto alla linea di base della persona.

**Analisi dell'andatura** — frequenza del passo, ampiezza, asimmetria e punto di ingresso/uscita: chi è
entrato e quando.

**Forense dello schermo** — finestre, orologio di sistema, cursore e barra delle applicazioni da una
registrazione dello schermo.

**Layout del documento** — campi, timbri, firme e font: chi ha prodotto il file e con quale software.

**Geo-verifica dell'immagine** — coerenza di cielo, ombre e meteo: l'immagine corrisponde al luogo e al
tempo dichiarati?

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

## Kit OSINT

La stessa interfaccia ha un cruscotto e un menu «Strumenti» con strumenti di verifica accanto al radar.
Ognuno dà uno stato, i segnali, le risultanze sul materiale, una ricostruzione 3D da controllare a occhio
e le stesse uscite (pagina HTML, video affiancato, spezzoni, pacchetto dati). Tutto quello che dicono è
un indizio perché una persona verifichi, non una prova.

| Strumento | Cosa fa |
|---|---|
| Pagine strappate | Rimette insieme strisce o coriandoli da una scansione; blocchi le coppie che si leggono bene e risolve il resto |
| Scritture danneggiate | Testo sbiadito, macchiato, bruciato o sfocato: versioni migliorate, letture, congetture facoltative del modello tra [parentesi quadre] |
| Dove e quando | Suoni, ronzio di rete, diversi aeromobili sentiti insieme (separati e riproducibili), posizione e ora d'inizio da due o più di essi cercati nei voli di tutto il mondo (archivio adsb.lol) o nelle tue tracce, ombre e sole, meteo registrato, le tue osservazioni, congetture facoltative del modello con ricerche web |
| Metadati | Dispositivo, ora, luogo e software che una foto o un video dichiarano |
| Provenienza dell'immagine | Fotogrammi chiave per i motori di ricerca inversa, riscontri con il materiale su questo PC, differenze tra le versioni |
| Forensics dei media | Rumore, livello di errore, aree copiate, spettro, rilevatori neurali facoltativi |
| Cartelli e targhe | Cartelli e targhe, confermati tra i fotogrammi |
| Riscontro facciale | Trova nei tuoi video le persone delle tue foto di riferimento; non cerca volti sul web |
| Traiettoria della penna | Una mano che scrive: la punta, la traiettoria, i tratti e le lettere probabili |
| Dita su tastiera | Il dito su una tastiera del telefono: i battiti, la griglia e le lettere probabili |
| Suoni da tastiera | I click dei tasti: quanti, quanto in fretta, dove si spezzano le parole |
| Linguaggio del corpo | Postura, gesti e autocontatti, con ipotesi marcate |
| Micro-espressioni | Espressioni involontarie brevi (<500 ms) che l'occhio nudo non vede |
| Stress della voce | Jitter, shimmer, HNR, riempitivi e pause rispetto alla linea di base della persona |
| Analisi dell'andatura | Frequenza del passo, ampiezza, asimmetria e punto di ingresso/uscita |
| Forense dello schermo | Finestre, orologio di sistema, cursore e barra delle applicazioni da una registrazione dello schermo |
| Layout del documento | Campi, timbri, firme e font |
| Geo-verifica dell'immagine | Cielo, ombre e meteo in coerenza con il luogo e il tempo dichiarati |

**Il luogo da ciò che si vede** (dentro Dove e quando): la foto è segmentata e cercata per oggetti che
aiutano a collocarla; un modello di visione (a tua scelta, ruta «Location hypotheses») può proporre
ipotesi e una ricerca sulla mappa; la ricerca — un'àncora come una scuola, e cosa c'è oltre a distanze
approssimative — è cercata su OpenStreetMap in ogni direzione di visione, con una vista prevista per i
candidati migliori; quattro o più punti marcati sia sulla foto sia sulla mappa danno la posizione della
fotocamera e una stima del piano. I candidati sono indizi: la mappa è incompleta (capanne ed edifici
piccoli spesso mancano) e luoghi simili sono comuni.

**Altri modi per collocare una foto** (tutti dentro Dove e quando):
- *Ritagliare ogni oggetto* (SAM2): ogni ritaglio ha pulsanti per copiarlo e aprire Yandex o Google
  Lens da incollarci; con la tua chiave Google Vision (segreto `google_vision`) la verifica web
  ufficiale gira da sola. Le persone non vengono ritagliate e i volti sono sfocati.
- *Indizi nominati*: una catena, una linea di bus o tram, un nome di luogo o di via, un tipo di idrante
  sono cercati su OpenStreetMap e le zone dove si incontrano sono classificate.
- *Profilo dell'orizzonte*: con montagne o colli, il profilo dell'orizzonte è confrontato con le
  altezze del terreno (provato solo su terreno sintetico).
- *Indagare da solo*: rilevatori e segmentazione descrivono la foto in testo, un modello assegnato a
  «Location hypotheses» (senza visione) sceglie cosa cercare (provato solo con un sostituto).
- *Confronto a livello di strada*: foto da Google Street View o Mapillary (le tue chiavi) o i tuoi
  screenshot sono confrontate punto per punto. Una foto notturna dall'alto contro una foto diurna di
  strada non si distingue dal caso.

**Posizione dagli aeromobili**: con tre sorvoli e l'ora del giorno nota entro un'ora, o sei senza
indizi, la ricerca mondiale ha trovato il posto giusto nei test costruiti su voli reali (con misure
simulate). Con tre e senza ora, molti luoghi combaciano allo stesso modo.

Il riconoscimento dei suoni (circa 350 MB) e i rilevatori neurali (circa 1 GB) si scaricano da
Hugging Face la prima volta che li attivi. Chiamate di rete facoltative, solo quando le attivi:
open-meteo.com (meteo), ricerca web (ipotesi del modello), l'archivio dei voli adsb.lol (posizione
dagli aeromobili, circa 3 GB al giorno). Le strade LLM «Location hypotheses» e «Damaged writing»
stanno in Impostazioni.

L'ordine automatico delle strisce strappate è un punto di partenza: molti tagli cadono fra le lettere e
non lasciano indizi, quindi aspettati di finirlo a mano.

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

Su Windows, `.\start.ps1` fa lo stesso in un passo: crea l'ambiente virtuale, scarica i modelli la prima
volta, avvia il server e apre il browser (`-NoBrowser` per tenerlo chiuso, `-Port` per un'altra porta).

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

### Server MCP (facoltativo)

Il kit OSINT è esposto anche come server MCP (`radar/mcp_server.py`, `mcp_server.cmd`): ogni strumento OSINT
diventa un tool che un client MCP come TaDaMoo può chiamare — elencare i tool, eseguirne uno su un file del
PC, elencare i casi, leggere un risultato. Gira su stdio:

```powershell
python -m radar.mcp_server        # oppure doppio clic su mcp_server.cmd
```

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
              fusione (fusion/), strade LLM (llm/), altre notizie (factcheck/), kit OSINT (osint/),
              server MCP (mcp_server.py), uscite (export/), connettori (connectors/), persone
              (profiles.py), server (server/)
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
