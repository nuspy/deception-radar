# Diario dei task — Deception Radar

## In corso adesso

- APK 1.1.0 da mandare al telefono quando torna in linea su Tailscale (intanto è nella release
  v1.1.0 su GitHub).

## In coda (senza GPU)

- Prova dell'audio della scheda nell'estensione su una chiamata vera (serve il clic sull'icona: non automatizzabile).
- Prova dell'app sul telefono (APK mandato con Taildrop ad andreas-s25-ultra).
- Zoom RTMS e bot Attendee: scritti, da provare quando ci saranno le credenziali e Attendee acceso.
- Compilazione iOS: il codice c'è, serve un Mac.

## In coda (con GPU)

- Nessuno.

## Decisioni in attesa dell'utente

- Cancellare il modello locale Qwen3-VL scaricato e non usato (circa 17 GB nella cache di Hugging Face).
- Chiavi Google Street View o Mapillary per il confronto automatico.
- Pubblicare su GitHub il kit OSINT (commit solo sul PC).
- Correggere la scelta dei file nell'app Android e ricompilare l'APK.

## Fatti

- 24/12/2026 — Analisi di dove guardano le persone nel video (richiesta dell'utente): per ogni volto
  inquadrato, testa + iride danno la direzione dello sguardo, misurata rispetto alla linea abituale della
  persona; freccia ed etichetta sul video (verso la telecamera / altrove / occhiata di lato), mai
  nell'indice. Nel motore (radar/video/gaze.py), nella timeline e nelle uscite. 3 test; verificato sulla
  console reale (clip Holmes: freccia in basso-sinistra dove guarda davvero).
- 24/12/2026 — Niente modelli visivi (scelta dell'utente): la ricerca autonoma passa al modello solo il
  testo di quello che i rilevatori trovano. Confronto con le immagini stradali per punti corrispondenti
  (Google Street View e Mapillary con le chiavi dell'utente, oppure schermate caricate). Misurato: foto
  notturna dall'alto contro street view diurna non si distingue dal caso. Prove T31, T32, T41, T43
  passate. Non provate le API di Google e Mapillary (mancano le chiavi).
- 24/12/2026 — Luogo dalle immagini, altro: ricerca autonoma (schiarire, segmentare, modello con visione,
  mappa, confronto, street view), skyline contro le quote del terreno, ritagli degli oggetti con SAM2 da
  cercare su Yandex/Lens (incolla a mano: Yandex rifiuta il caricamento automatico), Google Vision con
  chiave propria, indizi con un nome (catene, linee, vie, idranti) incrociati su OpenStreetMap. Provato
  dalla GUI (T31, T32, T41, T42). Non provati: un modello con visione vero, lo skyline su foto vere,
  Google Vision (manca la chiave), la ricerca autonoma sulla foto di Mosca.
- 24/12/2026 — Posizione dai rumori di più aerei: aerei separati anche se si sentono insieme (con l'audio
  di ciascuno), ricerca nei voli di tutto il mondo senza zona. Prova su voli veri con misure simulate:
  con 3 sorvoli e ora nota entro un'ora, punto giusto primo (290 m); con 6 sorvoli senza indizi, primo
  (390 m, 27 minuti, poi ridotti i candidati controllati: tempo nuovo non rimisurato); con 3 sorvoli senza
  ora non si può decidere.
- 24/12/2026 — Luogo da quello che si vede: segmentazione e oggetti, LLM con visione, ricerca su
  OpenStreetMap con relazioni spaziali, viste previste, punto di scatto e piano. Foto di Mosca
  dell'utente: 568 scuole confrontate, quella giusta era la seconda (confermata col satellite). Punto di
  scatto calcolato da sei angoli della scuola: a ridosso del palazzo che l'utente ricordava, piano 11 circa.
  Di notte la segmentazione sbaglia sulla parte lontana. LLM vero non ancora provato.
- 24/12/2026 — Kit OSINT nella stessa GUI (cruscotto iniziale e menu «Tools»): fogli del
  distruggidocumenti, scritte danneggiate, dove e quando (suoni, aerei, ombre, meteo, tue osservazioni in
  qualsiasi momento, ipotesi di un LLM con ricerche), metadati, provenienza delle immagini, controllo di
  falsi, cartelli e targhe (modelli di NeBuntesd), confronto di volti. Stesse uscite del radar e viste 3D.
  Provato dalla GUI: 10 prove del kit passate; giro completo con il radar, 5 prove fallite per un blocco
  momentaneo del motore e passate rifacendole. L'ordine automatico delle strisce è solo una partenza (si
  finisce a mano). Le strade LLM nuove («Location hypotheses», «Damaged writing») sono da assegnare in
  Impostazioni: provate con un agente finto, non con un LLM vero. Non ancora pubblicato su GitHub.

- 17/12/2026 — I modelli di lettura labiale li scarica l'app dalle fonti degli autori, dopo che
  l'utente ne accetta i termini (pagina «Lip reading» → «Download the lip reading models»; anche
  tools/install_lipreading.py): nessuna ridistribuzione, licenza rispettata (idea dell'utente).
  Verificato che lo scaricamento parte e funziona (codice dagli autori, inglese da Hugging Face,
  italiano da Dropbox). Su GitHub ora si pubblica tutto il ramo main, diario e piano compresi
  (richiesta dell'utente); restano fuori sessioni analizzate e dati di prova.

- 17/12/2026 — Pubblicata tadamoo.com/deception-radar/climbing-the-mirror.html (discorso di von der
  Leyen, 13 min 30 s, senza LLM, con lettura labiale): 146 frasi, 39 LIE, 2 FABRICATED, 8 incerte.
- 17/12/2026 — Lettura labiale da sola, senza rilevatore di menzogne (richiesta dell'utente): nella
  pagina «Lip reading» un video o un link nuovo; sul telefono la scheda «Lip reading» (fotocamera,
  galleria, link) e la voce «Lip reading» nel menu Condividi. La lettura la fa il PC. APK 1.1.0.
  Prove T26 e T27; giro senza LLM 25 su 25. Release v1.1.0 su GitHub.

- 17/12/2026 — Lettura labiale, fuori indice: labbra e voce a confronto (nota dove non coincidono molto
  più del solito), chi parla tra più volti, chi parla fuori microfono (sottotitolo sopra il volto),
  frasi senza audio lette dalle labbra; pagina «Lip reading» per una persona con trascrizione, video e
  sottotitoli. Modelli di terze parti solo ricerca (inglese Auto-AVSR; italiano, spagnolo, francese,
  portoghese KAIST) installati a parte con tools/install_lipreading.py. Prove T24 e T25; giro senza LLM
  23 su 23. Esito sul discorso: lettura quasi alla lettera in molte frasi; sul reel italiano ritrovate due
  frasi che Whisper aveva perso.

- 17/12/2026 — Scritto il piano di sviluppo in `docs/piano_sviluppo.md` e aggiornato con tutte le risposte.
- 17/12/2026 — Motore Argus funzionante su file: volto, voce, parole, fusione, spiegazioni. Un video di
  197 s si analizza in circa 80 s.
- 17/12/2026 — Identità delle persone con SFace e unione delle identità tra inquadrature (prima la stessa
  persona veniva divisa in più persone).
- 17/12/2026 — Parlanti con WavLM (scaricato: la cache era vuota) e scelta della voce del soggetto dal
  movimento delle labbra.
- 17/12/2026 — Server, GUI (desktop e telefono), pagina HTML, video affiancato e spezzoni.
- 17/12/2026 — Analizzato il discorso «The sanctions against Russia are here to stay» richiesto dall'utente;
  video affiancato mandato al telefono con Taildrop; pagina pubblicata su
  tadamoo.com/deceptios-radar/the-speech.html (contenitore `website`, cartella /opt/website/html).
- 17/12/2026 — Riscontro in rete tramite TaDaMoo in A2A funzionante (40-120 s per frase). Corretto il
  contextId troppo lungo.
- 17/12/2026 — Cattura della finestra di un'app con il suo solo audio (programma audiocap in C#,
  provato: cattura i 440 Hz del solo processo).
- 17/12/2026 — Estensione Chrome/Edge, connettori Zoom RTMS e Attendee, app Flutter e Argus Lite scritti.
- 17/12/2026 — Valutazione umana a cinque cursori, profili delle persone, regola delle fonti indipendenti
  nel riscontro.
- 17/12/2026 — 10 test di base del motore passati.
- 17/12/2026 — Primo giro di prove dalla GUI: 13 passate su 16. Corretti: verdetto che spariva subito
  quando la frase dopo cominciava, prova della webcam che contava i fotogrammi sbagliati.
- 17/12/2026 — Secondo giro: trovato e corretto un errore vero, `session.json` non si poteva sostituire
  su Windows mentre un'altra richiesta lo leggeva; ora c'è un lucchetto per file e si riprova.
- 17/12/2026 — Corretti anche: rete del volto che restava congelata dal vivo quando il volto usciva,
  micro-espressioni «strizzare gli occhi» contate durante i sorrisi, menu tagliati nella pagina delle strade.
- 17/12/2026 — Giro completo finale di prove dalla GUI: 19 passate su 19 (revisione 20261217-163144).
- 17/12/2026 — APK Android compilato (68,8 MB) e mandato con Taildrop al telefono.
- 17/12/2026 — Riscontro della frase delle lavatrici con la regola precisata: «mixed» (chip commerciali
  documentati da fonti indipendenti, la provenienza dalle lavatrici no). Pagina pubblicata aggiornata.
- 17/12/2026 — Compilazione Android: la cache Gradle condivisa (D:\Cache\gradle) si blocca su un controllo
  di file; l'app usa una cache sua in E:\Dev\gradle-home-deception-radar.

## Decisioni già prese

- 24/12/2026 — Del kit richiesto non si fanno: leggere cosa uno scrive o digita (penna, tastiera del
  telefono, rumore dei tasti) perché serve a sottrarre testi e password, e la lettura del pensiero dal
  corpo perché non funziona. Niente ricerca di volti in rete per dare un nome a sconosciuti: i volti si
  confrontano solo col materiale e i riferimenti caricati dall'utente.
- 17/12/2026 — Whisper si riusa da quello già sul PC, senza scaricare.
- 17/12/2026 — La scritta in inglese sull'inaffidabilità è sempre presente, nella GUI e in ogni uscita.
- 17/12/2026 — L'aspetto dell'analisi segue i due screenshot in `docs/`.
- 17/12/2026 — Parole sullo schermo dirette: «LIE», «VERDICT LOCKED 99.8%», «ATTENTION LOWERED».
- 17/12/2026 — Gli LLM passano da llmswitch, un fornitore per funzione, oppure da un harness.
- 17/12/2026 — Riscontro in rete solo a posteriori, nelle uscite; di base TaDaMoo in A2A; chiave A2A facoltativa.
- 17/12/2026 — Tutte le strade configurabili: ricerca diretta (DuckDuckGo, Firecrawl) o da harness; LLM
  diretto con llmswitch o tramite agente.
- 17/12/2026 — Integrazioni: finestra, poi estensione, poi Zoom, poi bot.
- 17/12/2026 — Progetto personale; distribuzione da valutare, con possibile esclusione dell'UE.
- 17/12/2026 — Nome Deception Radar, motore Argus.
- 17/12/2026 — Menzogna (LIE) e invenzione (FABRICATED) sono esiti distinti.
- 17/12/2026 — Valutazione umana da 0 a 100 su: veritiera, menzogna, inventata, poco convinta, non informata.
- 17/12/2026 — Nel riscontro «confirmed» vale solo con fonti indipendenti da chi parla; le fonti dello
  stesso schieramento sono «allineate».
- 17/12/2026 — L'indice di menzogna viene solo da voce ed espressioni. Parole, contraddizioni e
  plausibilità sono note fuori indice; le altre notizie sono solo un rimando neutro e non fanno da
  etichetta nei profili (in tempo di guerra la propaganda degrada le notizie).
- 17/12/2026 — Aggiunta la plausibilità del contenuto con un LLM: solo fatti tecnici, storici e di
  contesto, niente notizie né ricerche in rete; fuori dall'indice.
- 17/12/2026 — Niente avviso per i discorsi letti o provati. Niente etichetta «CONTRADICTED BY SOURCES».
- 17/12/2026 — La pagina pubblicata passa a tadamoo.com/deception-radar/the-speech.html.
- 17/12/2026 — La rete del volto diventa rossa man mano che i tratti si avvicinano alla menzogna e
  azzurro elettrico sui tratti di chi dice il vero (prima era bianca con zone rosse).
- 17/12/2026 — Radar più severo: soglie 0,50 (attenzione) e 0,65 (menzogna), curva più ripida
  (b 3,1, prove da 0,8 deviazioni). Il discorso di prova passa da 5 a 10 frasi segnalate su 21.
- 17/12/2026 — Frasi spezzate da Whisper: i frammenti che continuano la frase (scopo, causa,
  complemento, frammento corto che comincia con «From…», «And…») si riuniscono in un'affermazione sola.
  La plausibilità giudica le parti e la loro coerenza; l'insieme non vale più della parte più debole.
- 17/12/2026 — Altri volti: stacchi d'inquadratura riconosciuti e identità controllata lungo la
  traccia (prima un ascoltatore inquadrato a 0:50 veniva preso per l'oratrice). Il volto vale per la
  frase solo se chi parla è inquadrato e, con più volti, se è chiaro che muove lui le labbra;
  altrimenti solo la voce («VOICE ONLY»). Sugli altri volti un'etichetta con l'emozione visibile
  (dubbio, incredulità, rabbia, gioia, speranza, fiducia…), mai nell'indice.
- 17/12/2026 — Linea di base completa prima di giudicare (a posteriori): le prime frasi non si
  confrontano più solo con sé stesse.
- 17/12/2026 — Contesto di ogni frase (testo letto, discorso preparato, comizio, attacco, risposta,
  domanda inattesa, conversazione), parametrizzato in signals.json: base per contesto, pesi per riga
  (meno peso a ciò che la lettura altera da sé, più peso ai segnali difficili da controllare) e
  sensibilità. Scelta manuale nella scheda della frase.
- 17/12/2026 — Testo letto o recitato: la scala è appiattita al centro da entrambi i lati (copre le
  fughe e anche le emozioni sincere). Si allarga attorno al punteggio tipico della persona in quel
  contesto (×1,6 letto, ×1,3 discorso): sopra sale, sotto scende. Scartate due prove precedenti:
  avvicinare l'indice al 50% e partire da un minimo.
- 17/12/2026 — Le fughe a metà frase si confrontano con finestre di 3 s della stessa persona, non con
  frasi intere (le pause di un elenco in 3 s non sono paragonabili a quelle di una frase). Le risposte
  degli LLM non cambiano più il verdetto (prima cancellavano il picco).
- 17/12/2026 — Video da link: Facebook con link diretto a post e reel funziona (verificato con un reel).
  Per Instagram e i post privati: opzione «Video links» nelle impostazioni, che usa l'accesso del
  browser scelto (Firefox va meglio); messaggio chiaro quando un sito chiede l'accesso.
- 17/12/2026 — Telefono: scheda per mandare al PC un video della galleria o un link; l'app compare nel
  menu Condividi di Android (link da Facebook, Instagram, YouTube, TikTok, video da galleria o
  WhatsApp) e apre l'analisi del PC. Corretti l'abbinamento che si perdeva a ogni riavvio dell'app
  (porta interna casuale) e le chiamate a vuoto subito dopo l'abbinamento. Prove T22 e T23.
- 17/12/2026 — Linea di base dall'intero video, per contesto (scelta dell'utente: il primo minuto dava
  falsi allarmi quando chi parla cambia tono). Corretti: conteggi trattati come conteggi, dispersione
  minima della base per contesto, sopracciglia alzate mentre si parla non più micro-espressioni,
  frequenze non misurate sotto i 2 s. Reel Facebook di prova analizzato per intero.
- 17/12/2026 — Pubblicazione su GitHub (richiesta dell'utente): repository pubblico nuspy/deception-radar,
  licenza come TaDaMoo (Community and Commercial License), README in inglese e italiano, script dei
  modelli, release con APK, estensione e audiocap, pagina del profilo nuspy. Questo diario e il piano
  restano fuori dal repository pubblico (ramo «public» senza docs/task_diary.md e docs/piano_sviluppo.md);
  storia dei commit pubblicata com'è. Strade LLM predefinite del codice pubblico: nessuna (le
  impostazioni salvate sul PC dell'utente restano le sue, copia in routing.json.bak-20261217).
- 17/12/2026 — Interruttore RADAR_NO_LLM e prove `--no-llm` (richiesta dell'utente: lavorare senza
  LLM né agenti).
- 17/12/2026 — Discorso di prova ripubblicato su tadamoo.com/deception-radar/the-speech.html:
  8 LIE, 2 UNCERTAIN, 5 GENUINE su 15 affermazioni intere.
- 17/12/2026 — Fughe a metà frase: indice su finestre di 3 s; il verdetto è il picco che dura almeno
  due finestre, se supera quello della frase intera («Leak at 0:51–0:54»).

## Altri progetti aperti

- llmswitch (`C:\Projects\llmswitch`): libreria dell'utente per i fornitori LLM, usata da questo progetto.
- TaDaMoo (`E:\Projects\basalt`): harness locale, usato per il riscontro in rete.
- Personalities (`C:\Projects\Personalities`): il suo compose contiene il Firecrawl locale che il radar riusa.
