# Deception Radar — piano di sviluppo

Stato: piano del 17/12/2026, aggiornato due volte con le tue risposte (sezione 12). Nessun codice scritto finora.

## 1. In breve

Un programma che guarda e ascolta una persona che parla (video + audio insieme), misura i movimenti del volto, la
direzione dello sguardo, la voce e le parole, e segnala **le frasi su cui conviene fermarsi a guardare meglio**.
Mentre lavora mostra, accanto al video, la rete dei punti del volto e l'onda audio: le parti che si scostano dal
comportamento abituale della persona diventano rosse, e una riga di testo spiega subito il perché.
Alla fine produce su richiesta tre uscite (video affiancato, pagina HTML navigabile, video dei soli spezzoni).

Un solo motore di analisi sul PC (RTX 5090), molte porte d'ingresso: file, link, webcam, telefono, finestre delle app
di videochiamata, estensione del browser, integrazioni native dove esistono.

## 2. Cosa c'è già sul PC (si riusa, niente da scaricare)

- **Whisper large-v3**: `C:\Users\atain\.cache\whisper\large-v3.pt` (2,9 GB, formato openai-whisper; ci sono anche
  `medium`, `small`, `tiny`). Il pacchetto `openai-whisper 20250625` è già installato. Copia in formato transformers in
  `E:\AI\Models\LongCat\LongCat-Video-Avatar-1.5\whisper-large-v3`. In cache HF ci sono `faster-whisper-small` e
  `faster-whisper-base` (la cartella HF `openai--whisper-large-v3` invece è vuota: non usarla).
  Se serve la versione veloce (CTranslate2) di large-v3 la si **converte in locale** dalla copia transformers.
- Python 3.10 con `torch 2.11+cu130`, `mediapipe 0.10.33`, `opencv`, `av` (PyAV), `librosa`, `onnxruntime-gpu`,
  `transformers 5.3`, `fastapi`, `PySide6`.
- `ffmpeg 8.1` (build completa, NVENC), Node 24, Flutter (`E:\Dev\flutter`), Android SDK e `adb`, `uv`, .NET.
- Hardware: RTX 5090 32 GB, i9-14900K, 128 GB RAM. Spazio: E: 770 GB liberi.
- **llmswitch** (`C:\Projects\llmswitch`, la tua libreria): registro dei fornitori LLM e assegnazione di un fornitore
  a ogni funzione. Non è installata nel Python globale: si installa nell'ambiente del progetto in modo modificabile,
  puntando alla cartella, senza copiarla. Dettagli in 5.5.
- LLM locali già configurati su questa macchina (LM Studio `127.0.0.1:1234`, vLLM `127.0.0.1:8000`): oggi spenti.
- **TaDaMoo** (acceso, controllato il 17/12/2026). Le due porte sono al contrario di come le ricordavi:
  - **7232** = porta principale: risponde l'**agente** (modello `tadamoo-agent` su `/v1/chat/completions`,
    `/v1/messages`, `/v1/responses`) e qui sta anche il server **A2A** (`/a2a`, scheda in
    `/.well-known/agent-card.json`, capacità `ricerca`).
  - **7233** = porta del motore: **solo il modello**, senza agente né strumenti (`/v1`).
- **Firecrawl locale**: è il profilo `ricerca` di `C:\Projects\Personalities\docker-compose.yml` (sei container:
  Firecrawl sulla 3002, il suo browser, RabbitMQ, Postgres, Redis e SearXNG sulla 8090, che è chi fa la ricerca vera).
  Oggi è spento e Docker Desktop è chiuso. Dettagli in 5.6.
- Da scaricare restano solo cose piccole: il file del modello volto di MediaPipe (pochi MB), Silero VAD (2 MB),
  `praat-parselmouth`, `aiortc`, `yt-dlp`.

## 3. Due cose da sapere prima di partire

**Affidabilità.** Il video di riferimento («GPT-6.3 Astra», 99,8%, «Turtleneck: genuine», «Blood required») è un
montaggio fatto a posteriori, non uno strumento che misura. Nella ricerca vera i segnali del volto e della voce legati
alla menzogna sono deboli: i modelli vanno bene sul dataset su cui sono addestrati e crollano su persone e contesti
nuovi (lo dicono gli stessi lavori recenti: DOLOS, DecepBench 2025, DecepGPT 2026). Quindi «più potente» qui vuol
dire: più segnali, confronto con la linea di base della singola persona, spiegazione di ogni segnalazione, analisi
anche delle parole. Non vuol dire «indovina di più». È coerente con la scritta che hai chiesto.

**Legge.** In UE l'AI Act vieta i sistemi che deducono le emozioni sul lavoro e a scuola, e i dati del volto e della
voce di altre persone ricadono nel GDPR. Per ora il progetto è solo tuo: l'AI Act non mette obblighi a una persona
che usa un sistema per attività puramente personale e non professionale. Se un giorno lo distribuisci, l'esclusione
dell'UE nella licenza è una strada possibile, ma da sola non basta se il prodotto viene comunque offerto o usato in
UE: va accompagnata da dove lo si rende scaricabile. Si valuta allora.

## 4. Architettura

```
 INGRESSI                         MOTORE (PC, GPU)                        USCITE
 file / link ───────┐       ┌──────────────────────────┐        ┌─ GUI dal vivo (web)
 webcam + microfono ─┤       │ ingest → orologio unico  │        ├─ indice evidenze
 telefono (WebRTC) ──┤──────▶│ video │ audio │ testo    │───────▶├─ video affiancato
 finestra di un'app ─┤       │   fusione + spiegazioni  │        ├─ pagina HTML
 estensione browser ─┤       │   sessione su disco      │        └─ video degli spezzoni
 Zoom RTMS / bot ────┘       └──────────────────────────┘
```

- **Motore** (`core/`, Python): riceve da qualunque ingresso la stessa cosa (fotogrammi + audio PCM con tempo
  comune), produce un flusso di eventi (punti del volto, segnali, parole, frasi, evidenze) e lo scrive nella sessione.
  API: FastAPI, WebSocket per gli eventi, WebRTC (`aiortc`) per i flussi dal vivo.
- **Interfaccia** (`ui/`, React + Vite + TypeScript): una sola interfaccia web, mobile-first, usata sul PC, dal
  telefono, nel pannello dell'estensione e dentro Zoom/Teams. Sul PC si apre nel browser; più avanti un guscio Tauri.
- **Disegnatore unico** (`render/`, TypeScript su Canvas): disegna rete del volto, onda audio, scheda di stato e
  spiegazioni partendo dagli eventi. Lo stesso codice serve per la GUI dal vivo, per la pagina HTML e per i video
  esportati (Chromium senza finestra + WebCodecs, poi ffmpeg/NVENC per unire l'audio). Così le tre viste sono identiche.
- **App mobile** (`mobile/`, Flutter): telecamera remota per il PC, oppure analisi autonoma ridotta sul telefono.
- **Connettori** (`connectors/`): cattura finestra + audio di un'app su Windows, estensione Chrome/Edge, Zoom RTMS, bot.

Scelta scartata: GUI in PySide6. È già installata, ma non va sul telefono, e la pagina HTML e i pannelli dentro le
app di videoconferenza richiedono comunque il web: si farebbe il lavoro due volte.

## 5. Motore di analisi

### 5.1 Video (30 fotogrammi al secondo, dal vivo)

- Volti: rilevamento e inseguimento di più volti; si sceglie il soggetto (clic sul volto) o si segue chi parla
  (movimento delle labbra in accordo con l'audio).
- MediaPipe Face Landmarker: 478 punti, 52 coefficienti di espressione, posa della testa, iride.
- Segnali ricavati:
  - **Sguardo**: direzione, distoglimento, durata dei contatti, scatti laterali.
  - **Ammiccamento**: frequenza, durata, pause anomale (anche «0 blinks» come nel video di esempio).
  - **Espressioni**: unità d'azione (sopracciglia, labbra serrate, angoli della bocca, naso), asimmetria destra/sinistra,
    sorriso senza occhi.
  - **Micro-espressioni**: attivazioni brevissime (meno di mezzo secondo) che compaiono e spariscono. Limite dichiarato
    in GUI: a 25–30 fps e con video compresso se ne vede solo una parte; con webcam a 60 fps va meglio.
  - **Testa e corpo**: cenni, scuotimenti, irrigidimento, cambi di postura, mano sul volto (MediaPipe Hands/Pose).
  - **Battito dal colore della pelle** (rPPG), sperimentale: funziona solo con buona luce e video poco compresso;
    quando il segnale non è buono la riga mostra «n/d» invece di un numero.
- Ogni segnale appartiene a una zona del volto (sopracciglia, occhi, naso, guance, bocca, mandibola): è questo che
  permette di colorare di rosso **solo i punti e i tratti di rete della zona che si è scostata**.

### 5.2 Audio

- Silero VAD (chi parla e quando), separazione dei parlanti con le impronte vocali (`wavlm-base-plus-sv` è già in cache).
- Voce: altezza (media, escursione, salti), intensità, jitter, shimmer, rapporto armoniche/rumore, tremore
  (`praat-parselmouth`, `librosa`).
- Ritmo: velocità del parlato, pause piene e vuote, esitazioni, ripetizioni, false partenze, **tempo di latenza** tra
  fine della domanda e inizio della risposta.
- Onda audio: le barre dei tratti in cui la voce si scosta diventano rosse; sopra corre la curva dell'indice.

### 5.3 Parole (STT + analisi del testo)

- Whisper large-v3 già presente, con tempi parola per parola. Dal vivo: pezzi tagliati dal VAD, testo parziale ogni
  secondo circa (sulla 5090 large-v3 va molto più veloce del tempo reale). Lingua automatica.
- Divisione in **affermazioni** (frase o proposizione con un contenuto verificabile).
- Analisi con LLM (attraverso llmswitch, vedi 5.5): linguaggio evasivo, risposta che non risponde, distanziamento,
  eccesso di qualificatori, cambio di tempo verbale, dettaglio insolito, **contraddizioni con quanto detto prima nella
  stessa sessione**.
- **Riscontro in rete**: solo a posteriori, mai dal vivo (vedi 5.6).

### 5.4 Fusione e spiegazioni

- **Linea di base personale**: i primi 30–60 secondi (o tratti neutri scelti da te) definiscono il normale di quella
  persona; ogni segnale conta come scostamento da lì, non da una media universale.
- **Livello 1 (prima versione)**: punteggio trasparente a pesi. Per ogni affermazione si guardano i segnali nella sua
  finestra di tempo più i due secondi successivi; ognuno dà un contributo visibile. Nessuna scatola nera.
- **Livello 2**: modello di fusione addestrato su dataset pubblici (DOLOS, Real-life Trial, Bag-of-Lies, Box of Lies,
  T4-Deception), con codificatori congelati e misura dichiarata su dataset mai visti.
- **Livello 3**: LLM multimodale come secondo parere sulle sole affermazioni segnalate.
- **Menzogna o invenzione.** Un'affermazione falsa può essere una menzogna (la persona sa come stanno le cose e dice
  altro) oppure un'invenzione (non conosceva la risposta e l'ha costruita sul momento). Lasciano profili diversi e il
  radar li distingue con due etichette:
  - profilo di **controllo** → `LIE`: voce e volto trattenuti, pochi ammiccamenti, risposta pronta e levigata,
    linguaggio che prende le distanze;
  - profilo di **improvvisazione** → `FABRICATED`: risposta che parte in ritardo, pause piene, ritmo che rallenta,
    sguardo che si stacca mentre costruisce, dettagli generici o numeri tondi, autocorrezioni, particolari che cambiano
    quando l'argomento torna più avanti nella sessione.
  La spiegazione dice quale profilo ha pesato. Il riscontro in rete (5.6) aggiunge il suo pezzo: nomi, numeri o fatti
  di cui non esiste traccia da nessuna parte.
- **Spiegazione dal vivo**: appena la frase finisce compare una riga fatta con i contributi maggiori (subito, senza
  LLM), per esempio «voce più acuta del 18% rispetto alla linea di base, sguardo distolto per 1,4 s, risposta partita
  dopo 2,1 s». Entro un paio di secondi l'LLM la riscrive in forma discorsiva. La versione dettagliata finisce
  nell'indice delle evidenze.

Tempi obiettivo dal vivo: rete del volto entro 100 ms, onda audio continua, testo entro 1–2 s, indice della frase entro
mezzo secondo dalla fine della frase.

### 5.5 LLM attraverso llmswitch

Tutte le chiamate a un LLM passano da `llmswitch.Registry(app_name="deception-radar", consumers=(…))`. Ogni funzione
del radar è un «consumer» a cui assegni il fornitore che vuoi: funzioni diverse, fornitori diversi.

| Funzione (consumer) | Cosa fa | Quando | Fornitore adatto |
|---|---|---|---|
| `spiegazione_live` | riscrive in una frase la spiegazione a modello fisso | dal vivo | veloce, ragionamento `none` |
| `linguaggio` | segnali nelle parole dell'affermazione | dal vivo | veloce |
| `contraddizioni` | confronto con quanto detto prima nella sessione | dal vivo, in ritardo di qualche secondo | medio |
| `spiegazione_dettagliata` | scheda completa per indice, pagina HTML e video | a posteriori | il migliore disponibile |
| `affermazioni` | estrae le affermazioni verificabili (chi, cosa, quando, numeri) | a posteriori | il migliore disponibile |
| `riscontro` | giudica gli estratti trovati in rete rispetto all'affermazione | a posteriori | il migliore; vanno bene anche i CLI ad abbonamento |
| `giudizio_tipizzato` (facoltativo) | sì/no e punteggi calibrati su un estratto (Jev, `llmswitch.systemone`) | dal vivo | `jev` |

Come si aggancia:

- Il registro con le chiavi sta fuori dal repository (`%LOCALAPPDATA%\deception-radar\llm_providers.json`), come
  prevede llmswitch.
- Ogni funzione si può servire in due modi, sempre a tua scelta: **diretta** (un fornitore di llmswitch) oppure
  **tramite agente** (un harness di 5.7, che riceve la stessa richiesta e risponde con il suo modello e i suoi
  strumenti). La tabella delle strade è in 5.8.
- Nessuna strada è vietata a nessuna funzione. Accanto alle strade lente (CLI ad abbonamento, 5–15 s; agenti, da
  decine di secondi in su) la pagina mostra l'etichetta «slow», perché sulle funzioni dal vivo la risposta arriverebbe
  a frase ormai passata.
- Per i fornitori locali si usa `endpoint_for(consumer, carica=False)`: il radar usa il modello già in memoria e non ne
  carica mai uno di sua iniziativa. La VRAM serve anche a Whisper e alla fusione (circa 5–6 GB), quindi accanto resta
  posto per un modello LM Studio di taglia media.
- Il livello di ragionamento per richiesta viene da `reasoning_for(consumer, livello, max_tokens=…)`.
- Il motore è FastAPI e il blueprint di llmswitch è Flask: lo si monta così com'è sotto `/llm` con un adattatore WSGI,
  senza toccare llmswitch. La pagina «LLM» della GUI usa quelle rotte e il menu a tendina del ragionamento già pronto:
  elenco dei fornitori (aggiungi, prova, modelli) e tabella funzione → fornitore → modello → ragionamento.
- Se una funzione non ha un fornitore o il fornitore non risponde, il radar va avanti: la spiegazione dal vivo resta
  quella a modello fisso e la riga «Language» mostra «n/d».

### 5.6 Riscontro in rete (solo a posteriori)

Si lancia da una sessione già chiusa, dal bottone «Verify claims online». Non tocca l'analisi dal vivo.

1. `affermazioni` estrae dalla trascrizione le affermazioni verificabili: di base quelle segnalate, a scelta tutte
   (utile per le invenzioni dette con naturalezza, che il radar può non aver segnalato).
2. Per ognuna si cercano fonti in rete e si salvano titolo, editore, data, indirizzo ed estratto citato.
3. Esito: **contradicted**, **confirmed**, **mixed**, **no public record**, **appears invented** (i particolari
   citati non risultano da nessuna parte), con la motivazione.
4. Tutto finisce in `evidence.json` (`external_check`), con la data della ricerca e **chi ha risposto** (via interna
   o quale harness, con protocollo e modello).

Il riscontro **non cambia l'indice** calcolato su volto e voce: sta accanto. Così si vede anche il caso in cui il
radar ha detto «LIE» e le fonti confermano l'affermazione, o il contrario. Nelle uscite compare come descritto in 9.

**Chi fa i passi 2 e 3 si sceglie nelle impostazioni**, funzione per funzione:

- **Via diretta**: il radar cerca e legge le pagine da sé, poi la funzione `riscontro` giudica gli estratti. Due
  scelte separate, come nelle impostazioni di TaDaMoo:
  - *Cerca con*: **DuckDuckGo** (niente da accendere, nessuna chiave) oppure **Firecrawl** locale (con SearXNG dietro).
  - *Leggi le pagine con*: lettura semplice oppure **Firecrawl** (per i siti che vogliono JavaScript o rifiutano la
    lettura semplice).
  Con DuckDuckGo e lettura semplice non serve Docker.
- **Harness esterno**: il radar passa l'affermazione a un agente fuori dall'app, che cerca, legge e rielabora da sé
  e restituisce esito e fonti (5.7). **È la via di base su questo PC: TaDaMoo in A2A.** Se TaDaMoo non risponde il
  radar lo dice e propone la via diretta; non cambia strada da solo.

**Firecrawl locale, acceso e spento dal radar.** Tutto configurabile (indirizzo, comando di avvio, comando di
arresto, minuti di attesa); questi sono i valori per questo PC:

- Indirizzo: `http://127.0.0.1:3002`. Se risponde già, il radar lo usa e **lo lascia acceso** (lo sta usando altro).
- Avvio: `docker compose -f C:\Projects\Personalities\docker-compose.yml --profile ricerca up -d firecrawl`.
  Il nome del servizio in fondo serve: senza, Compose accende anche tutto il resto di Personalities.
- Arresto: `docker compose -f … --profile ricerca stop` dei sei container. `stop` e non `down`, che toglierebbe anche
  la rete e i container di Personalities.
- Se Docker Desktop è chiuso il radar lo apre e aspetta che risponda; a lavoro finito lo richiude solo se l'aveva
  aperto lui.
- Si spegne alla fine del riscontro, o dopo qualche minuto senza richieste.
- Non provato oggi: Docker è chiuso e non so se le immagini sono già scaricate. Se mancano, il primo avvio le scarica
  (alcuni GB). Si prova nella fase 3.

### 5.7 Harness esterni (configurabili)

Pagina «External harnesses» della GUI: un elenco di harness, ognuno con nome, protocollo, indirizzo, chiave
(facoltativa), tempo massimo e numero di richieste insieme. Ogni funzione del radar, nessuna esclusa, può essere
affidata a uno di questi harness al posto della via diretta (tabella in 5.8).

Due protocolli:

- **A2A** (Agent2Agent 1.0, HTTP+JSON). Il radar legge la scheda dell'agente, manda il compito con
  `POST /a2a/message:send` (parte di testo con la richiesta, parte di dati con la capacità da usare), aspetta con
  `blocking: true` oppure rilegge `GET /a2a/tasks/{id}`, e prende la risposta dagli `artifacts`. Un `contextId` per
  sessione del radar, così l'agente tiene il filo tra un'affermazione e l'altra.
- **API in stile OpenAI** (`/v1/chat/completions`; a scelta `/v1/responses` o `/v1/messages`): indirizzo, nome del
  modello, chiave, intestazione di sessione. Va bene per qualunque harness che risponda con l'agente dietro
  un'interfaccia OpenAI.

Valori già pronti per **TaDaMoo** (letti oggi dal server acceso e da `E:\Projects\basalt\docs\a2a-server.md`):

| Uso | Protocollo | Indirizzo | Note |
|---|---|---|---|
| Ricerca e rielaborazione con l'agente | A2A | `http://127.0.0.1:7232` | capacità `ricerca`; senza streaming; il compito si aspetta o si rilegge |
| Lo stesso, senza A2A | OpenAI | `http://127.0.0.1:7232/v1` | modello `tadamoo-agent`; torna solo la risposta finale; conversazione distinta con `X-Session-Id` |
| Solo modello, senza strumenti | OpenAI | `http://127.0.0.1:7233/v1` | non è un harness: si registra in llmswitch come fornitore `openai_compat` e si assegna alle funzioni di 5.5 |

Cose da sapere di TaDaMoo:

- Di base l'A2A risponde solo a questo PC e la chiave non è obbligatoria. **Oggi il radar chiama senza chiave**; il
  campo resta nella pagina e, se un giorno la attivi in TaDaMoo (Impostazioni > Rete > Agenti (A2A)), la incolli lì.
  La chiave sta fuori dal repository, accanto al registro di llmswitch.
- L'insieme di permessi consigliato per il radar: capacità `ricerca`, domande su `decide` (l'agente non si ferma ad
  aspettare una risposta che nessuno può dare).
- Oggi TaDaMoo cerca con DuckDuckGo e non ha un lettore di pagine. Per fargli usare Firecrawl locale lo si sceglie
  nelle sue impostazioni (l'indirizzo `127.0.0.1:3002` c'è già): in quel caso il radar accende Firecrawl prima di
  delegare e lo spegne dopo, con l'opzione «Start Firecrawl for the harness».

**Formato della risposta.** A qualunque harness il radar chiede lo stesso contenuto: esito, motivazione ed elenco
delle fonti (titolo, editore, data, indirizzo, estratto citato), in JSON. Se la risposta arriva come testo libero il
radar la richiede una volta nel formato giusto; se non arriva la salva com'è e la mostra come testo.

**Confermato dalla sessione TaDaMoo il 17/12/2026** (letto da codice e documenti di TaDaMoo):

- **A2A**: nessuno streaming, quindi si manda il compito e si rilegge `GET /a2a/tasks/{id}` ogni 10 secondi circa
  fino a uno stato finale (`COMPLETED`, `FAILED`, `CANCELED`, `REJECTED`, `INPUT_REQUIRED`). La risposta sta in
  `task.artifacts[].parts[].text`. I compiti vivono in memoria: se TaDaMoo si riavvia sono persi e il radar rimanda
  l'affermazione. `POST /a2a/tasks/{id}:cancel` serve al bottone «Stop» del radar.
- **Stile OpenAI sulla 7232**: il campo `model` è facoltativo; `stream: true` non è uno streaming vero (arriva solo la
  risposta finale in un colpo, con dei segnali di attesa nel mezzo). Se serve una chiave su `/v1` non è stato
  verificato: si prova alla prima chiamata.
- **Fonti**: non arrivano in un campo a parte, stanno solo nel testo. Per questo la richiesta del radar chiede un
  formato fisso (JSON nel testo) con indirizzo completo ed estratto per ogni fonte.
- **Tempi**: nessuna misura; è un agente a più passi su modello locale, quindi da decine di secondi a qualche minuto
  per affermazione. Tempo massimo di base 10 minuti per affermazione, regolabile. La GUI mostra l'avanzamento
  affermazione per affermazione e il riscontro si può interrompere e riprendere.
- **Una alla volta**: il motore di TaDaMoo serve una richiesta per volta; richieste insieme si rallentano a vicenda.
  Di base il radar ne manda una sola.
- **Da non fare**: usare la 7233 per le ricerche (non ha strumenti, e i suoi modelli ora risultano non caricati);
  lanciare il riscontro mentre stai usando la voce di TaDaMoo o un modello è in caricamento.
- **Testo della richiesta**: sulla 7232 un programma esterno lavora in modalità automatica, senza conferme. La
  richiesta del radar dice quindi in chiaro «solo ricerca e lettura, nessuna azione, nessun file».
- TaDaMoo non conosceva la posizione di Firecrawl locale: l'ho trovato io nel compose di Personalities (5.6).

### 5.8 La tabella delle strade (tutto configurabile)

Una sola pagina «Routing» dice, per ogni cosa che il radar chiede fuori da sé, quale strada prende. Si cambia senza
riavviare e vale dalla richiesta successiva. Sta in un file fuori dal repository
(`%LOCALAPPDATA%\deception-radar\routing.json`).

| Cosa | Strade possibili | Di base su questo PC |
|---|---|---|
| Accesso agli LLM, funzione per funzione (`spiegazione_live`, `linguaggio`, `contraddizioni`, `spiegazione_dettagliata`, `affermazioni`, `riscontro`, `giudizio_tipizzato`) | diretta con un fornitore di llmswitch · tramite agente con un harness | diretta con llmswitch |
| Ricerca in rete | DuckDuckGo · Firecrawl locale · harness | harness (TaDaMoo, A2A) |
| Lettura delle pagine | lettura semplice · Firecrawl locale · harness | harness (TaDaMoo, A2A) |
| Riscontro completo (cerca, legge, giudica) | diretta (le tre righe sopra, ognuna con la sua strada) · tutto a un harness | tutto a TaDaMoo in A2A |
| Harness | A2A · API in stile OpenAI | A2A |

In ogni sessione resta scritto quale strada ha servito ogni richiesta, così due riscontri fatti in modi diversi si
possono confrontare.

## 6. Interfaccia

Impostazione ripresa dai due screenshot in `docs/`: fondo blu notte, testo chiaro, azzurro per lo stato «in analisi»,
rosso per le segnalazioni.

- **Sinistra**: video sorgente con mirino agli angoli del volto e rete sottile sovrapposta; quando scatta la
  segnalazione il mirino diventa rosso e compare l'etichetta.
- **Destra, in alto**: intestazione (nome del motore, «video + voice > deception analysis»); scheda di stato con
  percentuale e barra (azzurra «ANALYSING…», rossa quando supera la soglia); **CLAIM** con la frase in corso;
  **SIGNALS** con una riga per segnale (Voice, Gaze, Blink, Micro-expression, Head, Speech rhythm, Language, Pulse) e
  il valore colorato.
- **Destra, nel cerchio**: la rete del volto ingrandita e raddrizzata, video ridotto in parallelo. Punti e tratti di
  rete passano da bianco a rosso zona per zona. Per l'aspetto si usa un sottoinsieme di circa 120 punti (rete leggibile
  come nello screenshot); i 478 servono ai calcoli.
- **Destra, in basso**: onda audio a barre con la curva dell'indice; riga di stato («MEASURING VOICE, GAZE &
  MICRO-EXPRESSION · 478 landmarks · 30 fps»).
- **WHY**: riquadro con la spiegazione dal vivo della segnalazione corrente.
- **Processi**: pannello che elenca i passaggi attivi (volto, punti, sguardo, ammiccamento, espressioni, VAD, altezza
  della voce, STT, linguaggio, fusione) con stato, fotogrammi al secondo e ritardo di ciascuno.
- **Evidenze**: linea del tempo con i segnaposto rossi ed elenco delle affermazioni segnalate; clic = riguarda.
- **Scritta fissa** in fondo, sempre visibile (testo in sezione 9).

### 6.1 Parole sullo schermo (dirette, come nello screenshot)

Testi in inglese. Il motore si chiama **Argus**: intestazione `Argus 1.0 · video + voice > deception analysis`.
Quattro colori: azzurro mentre analizza, rosso per la menzogna, arancio per l'invenzione, verde per il genuino.

- Durante la frase: `ARGUS IS ANALYSING…` · `90%` · `deception probability` (azzurro, barra che si riempie).
- Indice che sale oltre la prima soglia: `ATTENTION RAISED`.
- Frase chiusa sopra la soglia: `VERDICT LOCKED` · `LIE` · `99.8% confidence` (rosso); etichetta `LIE` accanto al
  mirino sul volto; rete e onda rosse nelle zone coinvolte.
- Frase chiusa sopra la soglia con profilo di improvvisazione: `VERDICT LOCKED` · `FABRICATED` · percentuale
  (arancio); etichetta `FABRICATED` accanto al mirino.
- Frase chiusa sotto la soglia: `VERDICT LOCKED` · `GENUINE` · percentuale (verde).
- Indice che rientra dopo una segnalazione: `ATTENTION LOWERED`.
- Righe dei segnali, valori secchi: `LIE`, `STILL LIE`, `0 blinks`, `averted 1.4 s`, `+18% pitch`, `none found`,
  `genuine`, `n/a`.
- A posteriori, sotto la frase: `✓ Contradicted by SEC complaint, 2018` · `✓ Confirmed by …` · `No public record` ·
  `Appears invented: no trace of …`.

La percentuale è l'indice prodotto dalla fusione (5.4), mostrato con un decimale come nello screenshot.

Telefono (360×640 e 390×844): tutto in colonna — video, scheda di stato, rete, onda; segnali ed evidenze in un foglio
che sale dal basso; bersagli di tocco da 48 px, niente azioni solo al passaggio del mouse, margini di sicurezza per
notch e barra dei gesti. Alla scrittura dell'interfaccia si usano le skill `frontend-design`, `ui-ux-pro-max` e
`dataviz`.

## 7. Ingressi

| Ingresso | Come | Note |
|---|---|---|
| File video | caricamento nella GUI | analisi più veloce del tempo reale |
| Video in rete | incolli il link, scarica `yt-dlp` | YouTube, Facebook, X, TikTok e simili |
| Webcam + microfono del PC | dal vivo | meglio 60 fps se la webcam li dà |
| Telefono come telecamera | app Flutter → WebRTC verso il PC, abbinamento con codice QR | rete di casa o Tailscale |
| Telefono autonomo | app Flutter con analisi sul dispositivo | versione ridotta (vedi sotto) |
| Finestra di qualunque app sul PC | cattura della finestra + audio della sola app | la via universale |
| Chiamate nel browser | estensione Chrome/Edge | prende il video di ogni partecipante |
| Zoom | Realtime Media Streams + Zoom App | integrazione nativa vera |
| Teams, Meet, Webex | bot che entra nella riunione | vedi dettaglio |

### 7.1 Piattaforme di videoconferenza: cosa permettono davvero (verificato il 17/12/2026)

- **Zoom** — la migliore. Realtime Media Streams (disponibile da giugno 2025): audio e video **per singolo
  partecipante** via WebSocket, senza bot visibile, SDK Python e Node. Serve un'app Zoom approvata dall'amministratore
  dell'account che ospita la riunione; costo a consumo. Il pannello del radar si mostra dentro Zoom come Zoom App.
- **Microsoft Teams** — possibile ma pesante. Bot con media gestiti dall'applicazione: accesso grezzo ad audio, video
  e schermo, però solo in C#/.NET, su macchina Windows in Azure, con permesso `Calls.AccessMedia.All` dato
  dall'amministratore; il bot compare tra i partecipanti. Il pannello si mostra come app di riunione di Teams.
- **Google Meet** — nessuna via nativa. La Meet Media API non è mai uscita dall'anteprima e Google la **spegne il
  15/01/2027**: non ci si costruisce sopra. I componenti aggiuntivi di Meet danno solo un pannello, non i flussi.
  Restano estensione del browser, bot o cattura della finestra.
- **Webex** — nessuna API per i flussi dal vivo; solo un bot che entra come partecipante con il Web SDK.
- **Jitsi, Whereby, Discord, Slack, GoTo** — estensione del browser o cattura della finestra.
- **Bot già pronti**: Attendee (codice aperto, si ospita in proprio; Zoom, Meet, Teams; Webex annunciato) e Vexa;
  Recall.ai (a pagamento; anche Webex, GoTo, Slack). Evitano di scrivere un bot per ogni piattaforma.
- **WhatsApp, Viber, Telegram, Signal, Messenger, FaceTime** — non hanno plugin né API per le chiamate, e sono cifrate
  da capo a capo: l'unica strada è catturare sul dispositivo dove la chiamata si vede.
  - Sul PC: WhatsApp Desktop, Viber e Telegram Desktop fanno videochiamate → cattura della finestra + audio dell'app.
  - Su Android: lo schermo si cattura (MediaProjection), ma l'audio delle chiamate non è leggibile da altre app → si usa
    il microfono in vivavoce. Da confermare con una prova sul telefono.
  - Su iPhone: estensione di trasmissione ReplayKit (cattura lo schermo di tutte le app, ma ha 50 MB di memoria) → può
    solo mandare il flusso al PC; audio delle chiamate limitato. Da confermare con una prova.

**Scelta consigliata**: prima la cattura universale sul PC (una sola cosa da fare e copre tutte le app, senza
dipendere da permessi di nessuno), poi l'estensione del browser (video pulito per partecipante), poi Zoom RTMS; Teams
e i bot per ultimi.

### 7.2 App mobile (Flutter, iOS e Android)

- **Modo telecamera**: manda video e audio al PC e mostra il radar ricevuto dal PC. È la prima cosa da fare.
- **Modo autonomo**: MediaPipe sul telefono per il volto, Whisper `small` o `base` (già presenti sul PC, da convertire
  per il telefono) per le parole, fusione di livello 1. Niente LLM locale: le spiegazioni restano quelle a modello
  fisso, oppure le chiede al PC quando è raggiungibile. La sessione si può poi passare al PC per l'analisi completa.

## 8. Sessione e indice delle evidenze

Ogni analisi è una cartella in `sessions/<data>_<nome>/`:

- `original.mp4` — il video sorgente (o la registrazione del flusso dal vivo).
- `landmarks.bin` — punti del volto per fotogramma (compatto).
- `signals.parquet` — tutti i segnali nel tempo, con la linea di base.
- `transcript.json` — parole con i tempi e chi le dice.
- `evidence.json` — l'indice: per ogni affermazione segnalata il testo, inizio e fine, esito (`LIE` o
  `FABRICATED`) con il profilo che l'ha deciso, indice, contributo di ogni
  segnale con valore misurato e valore di base, zone del volto coinvolte, spiegazione breve e dettagliata, eventuale
  riscontro esterno, nota e giudizio tuoi (confermo / scarto / da rivedere).
- `session.json` — sorgente, modelli e versioni usati, impostazioni, soglia.

Un archivio SQLite elenca le sessioni. Nella GUI l'indice si filtra per segnale, per soglia e per parlante; ogni voce
riapre il video qualche secondo prima con rete, onda e spiegazione di quel momento. Le sessioni si possono rianalizzare
con impostazioni diverse senza toccare l'originale.

## 9. Uscite (su richiesta, da una sessione)

1. **Video completo affiancato**: originale a sinistra, pannello di analisi a destra (rete, onda, scheda di stato,
   segnali, spiegazione), 1920×1080, H.264.
2. **Pagina HTML**: video originale, trascrizione completa con le frasi segnalate in rosso; clic sulla frase = il video
   salta a pochi secondi prima (3 s, regolabile) e si apre la scheda con i segnali misurati, i valori di base, le zone
   del volto e la spiegazione dettagliata. Accanto al video gira la stessa rete animata della GUI. Cartella
   autosufficiente (`report.html` + video + dati incorporati), si apre con doppio clic senza server e funziona sul
   telefono.
3. **Video dei soli spezzoni**: per ogni segnalazione il tratto originale con qualche secondo prima e dopo, l'analisi
   affiancata e la spiegazione; cartello con la frase tra uno spezzone e l'altro.

Quando il riscontro in rete (5.6) è stato fatto, entra nelle uscite così:

- **Video affiancato e spezzoni**: riga sotto la frase, come nello screenshot (`✓ Contradicted by SEC complaint, 2018`),
  che compare quando la frase si chiude; negli spezzoni anche sul cartello tra uno e l'altro. In coda al video un
  cartello «Sources» con l'elenco delle fonti e la data della ricerca.
- **Pagina HTML**: nella scheda dell'affermazione un riquadro «External record» con esito, estratto citato, collegamenti
  alle fonti e data della ricerca; in cima alla pagina un riepilogo di tutte le affermazioni con due colonne distinte,
  esito del radar ed esito delle fonti, filtrabile (per esempio «LIE ma confermata», «GENUINE ma smentita»,
  «FABRICATED e senza traccia»). In fondo alla scheda una riga dice chi ha fatto il riscontro (via interna o nome
  dell'harness) e quando.

In tutte e tre, e nella GUI, sempre presente:

> This analysis must not be considered evidence. It is only a generic indication of points of attention highlighted by
> an automated system, meant solely as suggestions of what to look at during a human review. Individual communication
> traits are subjective and not universal: they cannot be the same for everyone, and this system must be considered
> unreliable.

## 10. Fasi

Ogni fase si chiude quando la prova passa sull'applicazione avviata davvero, dalla GUI.

- **Fase 0 — Fondamenta.** `git init`, ambiente `uv`, formato della sessione, schema degli eventi, colori e misure
  dell'interfaccia. *Chiusa quando*: il motore parte e la GUI vuota si collega.
- **Fase 1 — File video, tutto il percorso.** Volto + audio + Whisper + fusione di livello 1; llmswitch agganciato con
  la pagina «LLM» e le funzioni `spiegazione_live` e `linguaggio`; GUI con rete, onda, scheda di stato, segnali,
  spiegazione, indice delle evidenze. *Chiusa quando*: carichi un'intervista dalla GUI, assegni un fornitore a una
  funzione e rivedi ogni segnalazione dall'indice.
- **Fase 2 — Dal vivo.** Webcam e microfono, linea di base nei primi secondi, pannello dei processi, registrazione
  della sessione. *Chiusa quando*: dieci minuti di ripresa continua senza che i ritardi crescano.
- **Fase 3 — Le tre uscite e il riscontro in rete.** Disegnatore in modalità esportazione, pagina HTML, spezzoni;
  riscontro a posteriori (5.6) con le funzioni `affermazioni`, `riscontro` e `spiegazione_dettagliata`, per via
  diretta (DuckDuckGo, e Firecrawl acceso e spento dal radar) e per harness esterno (5.7: TaDaMoo in A2A e in stile
  OpenAI), scelte dalla pagina «Routing» (5.8). *Chiusa quando*: le tre uscite si aprono, corrispondono a ciò che
  mostrava la GUI e riportano le fonti trovate, con lo stesso video passato per ognuna delle strade; alla fine
  Firecrawl e Docker sono come erano prima.
- **Fase 4 — Cattura universale sul PC.** Scelta della finestra, audio della sola app, scelta del volto in una griglia
  di partecipanti. *Chiusa quando*: analisi dal vivo di una chiamata Teams, una Meet nel browser e una WhatsApp Desktop.
- **Fase 5 — Telefono.** App Flutter: prima modo telecamera, poi modo autonomo; prove di cattura schermo su Android e
  iPhone. *Chiusa quando*: il telefono fa da telecamera al PC e analizza da solo un video breve.
- **Fase 6 — Estensione del browser.** Chrome/Edge: video per partecipante da Meet, Teams web, Zoom web, Jitsi; radar
  nel pannello laterale. *Chiusa quando*: analisi di una riunione Meet con due partecipanti distinti.
- **Fase 7 — Integrazioni native.** Zoom RTMS + Zoom App; poi bot (Attendee) per Meet e Teams; bot Teams nativo solo
  se serve davvero.
- **Fase 8 — Motore più forte** (in parallelo dalla fase 3): contraddizioni nella sessione, giudizi tipizzati, rPPG,
  fusione di livello 2 addestrata e misurata su dataset mai visti, livello 3.

Le fasi 1–3 sono il prodotto minimo che già fa tutto ciò che hai chiesto su file e webcam. La fase 4 da sola copre
tutte le app di videochiamata sul PC.

## 11. Prove

- Uno script unico avvia l'applicazione vera e la guida dalla GUI (Playwright): carica un video, avvia, apre le
  evidenze, chiede le uscite. Per ogni azione controlla che la chiamata arrivata al motore abbia i parametri impostati
  nella GUI.
- Controlli automatici: file attesi nella sessione, tempi delle frasi, salto del video al clic nella pagina HTML,
  presenza della scritta fissa in ogni uscita.
- A fine giro lo script apre una pagina HTML di revisione: per ogni prova lo screenshot o l'anteprima, cosa guardare,
  una casella per le note e il bottone «Pubblica» che scrive il `.md` con le sole prove segnalate.
- Video di prova: interviste pubbliche in più lingue, più registrazioni tue con frasi vere e false concordate.

## 12. Decisioni

### Prese il 17/12/2026

1. **Parole sullo schermo**: dirette, come nello screenshot («LIE», «VERDICT LOCKED 99.8%», «ATTENTION LOWERED»…).
   La scritta fissa mette chi guarda nell'ottica giusta. Vocabolario in 6.1.
2. **LLM**: attraverso llmswitch (`C:\Projects\llmswitch`), un fornitore per ogni funzione. Dettagli in 5.5.
3. **Riscontro in rete**: sì, solo a posteriori, e riportato nelle uscite. Dettagli in 5.6 e 9.
4. **Ordine delle integrazioni**: cattura universale → estensione del browser → Zoom → bot.
5. **Uso**: per ora solo progetto personale. Distribuzione da valutare più avanti, con possibile esclusione dell'UE
   nella licenza.
6. **Nome**: Deception Radar.

7. **Nome del motore**: Argus.
8. **Ricerca per il riscontro**: Firecrawl locale (quello di Personalities), acceso dal radar quando serve e poi
   spento. In alternativa, configurabile, un harness esterno via A2A o via API in stile OpenAI; per noi TaDaMoo.
9. **Riscontro di base** sulle sole affermazioni segnalate, con l'opzione «tutte».
10. **Menzogna e invenzione** sono due esiti distinti: `LIE` e `FABRICATED`.

11. **Via di base per il riscontro** su questo PC: TaDaMoo in A2A.
12. **Chiave A2A**: facoltativa, oggi non configurata.
13. **Tutte le strade restano configurabili** (5.8): ricerca diretta con Firecrawl o DuckDuckGo oppure da harness;
    accesso agli LLM diretto con llmswitch oppure tramite agente.

### Ancora aperte

Nessuna. Si può partire dalla fase 0.

## 12-bis. Stato della realizzazione (17/12/2026)

Fatto e provato sull'applicazione avviata:
- fasi 1-3: file e link, dal vivo con webcam, GUI, indice delle evidenze, le tre uscite, riscontro in rete;
- fase 4: cattura della finestra con l'audio della sola app (`connectors/audiocap`);
- fase 8 in parte: contraddizioni e linguaggio con LLM, giudizi tipizzati (Jev), battito (rPPG),
  secondo parere visivo (livello 3), profili delle persone con pesi personali.

Scritto ma non ancora provato dal vero: estensione del browser su una chiamata, app Flutter sul
telefono, Zoom RTMS (servono credenziali e un'app approvata), bot Attendee (serve Attendee acceso),
compilazione iOS (serve un Mac).

Differenze rispetto al piano:
- I segnali per fotogramma si salvano in `frames.npz` (non parquet: pyarrow non c'è).
- WavLM non era nella cache (cartella vuota): scaricato (380 MB). Aggiunto SFace (37 MB) per
  riconoscere la stessa persona tra un'inquadratura e l'altra.
- Il livello 2 «addestrato su dataset pubblici» non è stato fatto: DOLOS e gli altri richiedono una
  richiesta d'accesso. Al suo posto i pesi personali dei profili, con le etichette dell'utente.
- App del telefono: guscio Flutter che serve la pagina mobile da 127.0.0.1 (fotocamera nel WebView);
  Argus Lite gira in quella pagina con MediaPipe per il web.
- Riscontro in rete: aggiunta la regola delle fonti indipendenti (decisa dall'utente) e l'esito
  «only aligned sources».
- Regola dell'utente (17/12/2026): l'indice viene solo da voce ed espressioni. Le righe «Language» e
  «Consistency» e la nuova «Content plausibility» (LLM, solo ragionamento tecnico, storico e di
  contesto, niente notizie) sono note fuori indice. Le altre notizie sono un rimando neutro e non
  fanno da etichetta nei profili.

## 13. Fonti consultate

- Zoom Realtime Media Streams: https://developers.zoom.us/docs/rtms/sdk/ · https://github.com/zoom/rtms ·
  https://developers.zoom.us/changelog/rtms/june-25-2025/
- Google Meet, note di rilascio (chiusura della Media API): https://developers.google.com/workspace/meet/release-notes
- Teams, bot con media dal vivo:
  https://learn.microsoft.com/en-us/microsoftteams/platform/bots/calls-and-meetings/requirements-considerations-application-hosted-media-bots
- Webex: https://community.cisco.com/t5/webex-for-developers/media-access/m-p/5348684 ·
  https://developer.webex.com/blog/how-to-build-meeting-bots-for-webex
- Bot: https://github.com/attendee-labs/attendee · https://github.com/Vexa-ai/vexa ·
  https://recall.ai/product/meeting-bot-api
- Ricerca: DOLOS https://arxiv.org/abs/2303.12745 · DecepBench https://neurips.cc/virtual/2025/loc/san-diego/129739 ·
  DecepGPT / T4-Deception https://arxiv.org/pdf/2603.23916v1
