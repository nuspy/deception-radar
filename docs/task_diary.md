# Diario dei task — Deception Radar

## In corso adesso

- Niente. Si aspetta la revisione dell'utente (pagina di revisione, app sul telefono).

## In coda (senza GPU)

- Prova dell'audio della scheda nell'estensione su una chiamata vera (serve il clic sull'icona: non automatizzabile).
- Prova dell'app sul telefono (APK mandato con Taildrop ad andreas-s25-ultra).
- Zoom RTMS e bot Attendee: scritti, da provare quando ci saranno le credenziali e Attendee acceso.
- Compilazione iOS: il codice c'è, serve un Mac.

## In coda (con GPU)

- Nessuno.

## Decisioni in attesa dell'utente

- Nessuna.

## Fatti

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
- 17/12/2026 — Domanda aperta, solo analizzata: frasi spezzate da Whisper (es. chip dalle
  lavastoviglie + «per riparare l'hardware militare»). Proposta: riunire i frammenti che continuano
  la frase prima e far valutare all'LLM le singole parti. Da fare solo se l'utente lo chiede.

## Altri progetti aperti

- llmswitch (`C:\Projects\llmswitch`): libreria dell'utente per i fornitori LLM, usata da questo progetto.
- TaDaMoo (`E:\Projects\basalt`): harness locale, usato per il riscontro in rete.
- Personalities (`C:\Projects\Personalities`): il suo compose contiene il Firecrawl locale che il radar riusa.
