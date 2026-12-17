# Diario dei task — Deception Radar

## In corso adesso

- Niente. Il piano è aggiornato; si aspetta il via per la fase 0.

## In coda (senza GPU)

- Fase 0: preparare il progetto (git, ambiente Python, formato della sessione, schema degli eventi).
- Fase 3: le tre uscite (video affiancato, pagina HTML, video degli spezzoni) e il riscontro in rete a posteriori,
  per via interna con Firecrawl e per harness esterno con TaDaMoo.
- Fase 4: cattura della finestra e dell'audio di un'app sul PC.
- Fase 5: app per telefono (prima telecamera per il PC, poi analisi autonoma).
- Fase 6: estensione per Chrome ed Edge.
- Fase 7: Zoom nativo, poi bot per Meet e Teams.

## In coda (con GPU)

- Fase 1: analisi di un file video dall'inizio alla fine, con la GUI e con llmswitch agganciato.
- Fase 2: analisi dal vivo con webcam e microfono.
- Fase 8: motore più forte (contraddizioni, giudizi tipizzati, battito, modello addestrato).

## Decisioni in attesa dell'utente

- Nessuna. Manca solo il via per la fase 0.

## Fatti

- 17/12/2026 — Scritto il piano di sviluppo in `docs/piano_sviluppo.md`. Controllato cosa c'è sul PC: Whisper
  large-v3 è già presente e si riusa. Controllato cosa permettono Zoom, Teams, Meet e Webex.
- 17/12/2026 — Aggiornato il piano con le sei risposte dell'utente. Letto il progetto llmswitch per capire come
  agganciarlo (si trova in `C:\Projects\llmswitch`, non in `llm-switch`).
- 17/12/2026 — Trovato Firecrawl locale: è il profilo `ricerca` del compose di `C:\Projects\Personalities`. Oggi è
  spento e Docker è chiuso: l'avvio non è stato provato.
- 17/12/2026 — Controllate le porte di TaDaMoo sul server acceso: 7232 risponde l'agente e c'è l'A2A, 7233 è solo il
  modello (al contrario di come ricordava l'utente).
- 17/12/2026 — Aggiunti al piano: harness esterni configurabili (A2A e API in stile OpenAI), Firecrawl acceso e
  spento dal radar, esito «FABRICATED» per le affermazioni inventate.

- 17/12/2026 — Arrivata la risposta della sessione TaDaMoo: conferma porte e A2A, aggiunge tempi (minuti per
  affermazione), una richiesta alla volta, fonti solo nel testo. Riportato nella sezione 5.7 del piano.

- 17/12/2026 — Aggiunta al piano la tabella delle strade (sezione 5.8): per ogni funzione si sceglie tra via diretta
  e harness. Aggiunto DuckDuckGo come ricerca diretta senza Docker.

## Decisioni già prese

- 17/12/2026 — Whisper per la trascrizione si riusa da quello già sul PC, senza scaricare.
- 17/12/2026 — La scritta in inglese sull'inaffidabilità è sempre presente, nella GUI e in ogni uscita.
- 17/12/2026 — L'aspetto dell'analisi segue i due screenshot in `docs/`.
- 17/12/2026 — Le parole sullo schermo sono dirette: «LIE», «VERDICT LOCKED 99.8%», «ATTENTION LOWERED».
- 17/12/2026 — Gli LLM si usano attraverso llmswitch, con un fornitore diverso per ogni funzione.
- 17/12/2026 — Il riscontro delle affermazioni in rete si fa solo a posteriori e compare nelle uscite.
- 17/12/2026 — Ordine delle integrazioni: cattura della finestra, poi estensione del browser, poi Zoom, poi i bot.
- 17/12/2026 — Per ora è un progetto personale. Distribuzione da valutare, con possibile esclusione dell'UE nella licenza.
- 17/12/2026 — Il nome resta Deception Radar. Il motore si chiama Argus.
- 17/12/2026 — Per il riscontro si usa Firecrawl locale: il radar lo accende quando serve e poi lo spegne.
- 17/12/2026 — In alternativa il riscontro si può delegare a un harness esterno configurabile; per noi TaDaMoo.
- 17/12/2026 — Il riscontro parte dalle sole affermazioni segnalate, con l'opzione «tutte».
- 17/12/2026 — Un'affermazione falsa può essere una menzogna o un'invenzione: due esiti distinti.
- 17/12/2026 — Via di base per il riscontro su questo PC: TaDaMoo in A2A.
- 17/12/2026 — La chiave A2A è facoltativa e per ora non è configurata.
- 17/12/2026 — Tutte le strade restano configurabili: ricerca diretta con Firecrawl o DuckDuckGo oppure da harness;
  accesso agli LLM diretto con llmswitch oppure tramite agente.

## Altri progetti aperti

- llmswitch (`C:\Projects\llmswitch`): libreria dell'utente per i fornitori LLM, usata da questo progetto.
- TaDaMoo (`E:\Projects\basalt`): harness locale, usato come harness esterno per il riscontro.
- Personalities (`C:\Projects\Personalities`): il suo compose contiene il Firecrawl locale che il radar riusa.
