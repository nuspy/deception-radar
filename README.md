# Deception Radar · motore Argus

Analisi di video e audio insieme: punti del volto, sguardo, ammiccamento, espressioni e
micro-espressioni, testa e mani, voce, ritmo e parole. Ogni segnale si misura rispetto alla
**linea di base della persona**; le frasi che se ne scostano si segnalano con il motivo.

> **This analysis must not be considered evidence.** It is only a generic indication of points of
> attention highlighted by an automated system, meant solely as suggestions of what to look at during
> a human review. Individual communication traits are subjective and not universal: they cannot be the
> same for everyone, and this system must be considered unreliable.

La scritta è sempre visibile: nella GUI, nella pagina HTML, in ogni fotogramma dei video esportati.

## Avvio

```powershell
.\.venv\Scripts\python.exe -m radar serve --open        # http://127.0.0.1:7340
```

Prima volta (già fatto su questo PC):

```powershell
uv venv .venv --python <python 3.10> --system-site-packages     # riusa torch, mediapipe, whisper, opencv…
uv pip install --python .venv\Scripts\python.exe -e C:\Projects\llmswitch praat-parselmouth a2wsgi ddgs windows-capture "yt-dlp[default]"
uv pip install --python .venv\Scripts\python.exe --no-deps silero-vad
cd ui; npm install; npm run build; npx vite build --config vite.mobile.config.ts
dotnet publish connectors\audiocap -c Release -o connectors\audiocap\bin
```

Modelli: Whisper si riusa da `~/.cache/whisper` (nessun download). In `models/` stanno i modelli
piccoli di MediaPipe (volto, mani) e SFace (identità del volto, OpenCV, Apache 2.0); WavLM per le
voci sta nella cache di Hugging Face.

Riga di comando: `python -m radar analyze <file o link>`, `python -m radar export <sessione> video|html|clips`,
`python -m radar factcheck <sessione> [--all] [--claims 3,7]`.

## Come lavora Argus

| Parte | Cosa |
|---|---|
| Volto | MediaPipe Face Landmarker (478 punti, 52 coefficienti, posa); persone riconosciute tra un'inquadratura e l'altra con SFace; il soggetto è chi sta più in scena, o chi scegli |
| Segnali del volto | sguardo distolto o fisso, ammiccamenti (frequenza, soppressione, rimbalzo dopo la frase), micro-espressioni sotto 0,5 s, labbra serrate, sopracciglia, asimmetria, sorriso senza occhi, rigidità della testa, cenni in contrasto con sì/no, mano al volto, battito dal colore della pelle (sperimentale) |
| Voce | Silero VAD, altezza e intensità, jitter, shimmer, armonicità (Praat), parlanti con WavLM; il soggetto è la voce che muove le labbra del soggetto |
| Parole | Whisper large-v3 con i tempi delle parole; esitazioni, attenuazioni, rafforzativi, vaghezza, autocorrezioni, distanza; LLM se configurato |
| Fusione | punteggio trasparente a pesi (`radar/assets/signals.json`), curva logistica → indice; profilo di controllo → **LIE**, profilo d'improvvisazione → **FABRICATED** |

Ogni verdetto porta la spiegazione (i tre segnali più pesanti con valore misurato e valore di base),
le zone del volto coinvolte (rete rossa) e l'andamento dell'indice durante la frase.

## Sorgenti

- **File** (trascina nella GUI) e **video online** (YouTube, Facebook, X, TikTok… con yt-dlp).
- **Webcam** del PC dal vivo (WebRTC dal browser al motore).
- **Finestra di un'app** con **il suo solo audio**: Teams, Zoom, WhatsApp, Viber, Telegram, Skype,
  Signal, Meet nel browser (Windows Graphics Capture + `connectors/audiocap`, cattura per processo).
- **Telefono**: app `mobile/` (Android; il codice iOS c'è ma va compilato su un Mac). Telecamera per
  Argus sul PC, oppure **Argus Lite** che analizza sul telefono. Si abbina col codice QR della GUI.
- **Estensione** Chrome/Edge (`connectors/extension`, «Carica estensione non pacchettizzata»):
  un partecipante di Meet, Teams, Zoom web, Webex, Jitsi, Whereby; radar nel pannello laterale.
- **Zoom Realtime Media Streams** (flussi per partecipante, serve un'app Zoom approvata) e **bot
  Attendee** per Meet, Teams, Zoom: Impostazioni → Connectors.

## Uscite (da una sessione chiusa)

1. **Video affiancato**: originale con la rete del volto a sinistra, analisi a destra, avviso in fondo.
2. **Pagina HTML** autosufficiente (anche da telefono): video, trascrizione con le frasi in rosso;
   un clic porta il video a pochi secondi prima e apre la spiegazione dettagliata.
3. **Video degli spezzoni**: un cartello e lo spezzone per ogni frase segnalata, fonti in coda.

## Riscontro in rete (a posteriori)

Di base tramite **TaDaMoo in A2A** (`http://127.0.0.1:7232`, capacità `ricerca`); in alternativa
ricerca diretta (DuckDuckGo o Firecrawl locale, acceso e spento dal radar) con giudizio di un LLM.
Esiti: contradicted, confirmed, **only aligned sources**, mixed, no public record, appears invented.
«Confirmed» richiede almeno una fonte **indipendente** da chi parla e che sostenga l'affermazione
esatta (regola decisa il 17/12/2026). L'esito sta accanto al verdetto del radar, non lo cambia.

## LLM e harness: tutto configurabile

Impostazioni → Routing: ogni funzione (spiegazione dal vivo, linguaggio, contraddizioni, spiegazione
dettagliata, affermazioni verificabili, giudizio del riscontro, giudizi tipizzati Jev) va **diretta**
a un fornitore di **llmswitch** (`/llm`, stesso registro e menu) o **tramite un agente** (A2A o API
in stile OpenAI). Senza strada il radar usa spiegazioni a modello fisso e conteggi.

## Persone e valutazione umana

Nella scheda di ogni frase cinque cursori 0–100: veritiera, menzogna consapevole, inventata, poco
convinta / in dubbio, non informata (legge un testo altrui). La pagina **People** raccoglie i video di
una persona: linea di base da tutti i suoi video e, con abbastanza frasi etichettate (10 false, 30
vere), pesi personali usati solo se, lasciando fuori un video alla volta, funzionano meglio dei pesi
generali.

## Prove

- `python -m pytest` — parti pure del motore.
- `python e2e/run_gui_tests.py` — prove sull'applicazione avviata, dalla GUI, con verifica delle
  chiamate arrivate al motore; a fine giro apre la pagina di revisione con «Pubblica».

## Struttura

```
radar/            motore (engine.py), sorgenti (ingest/), volto (video/), voce (audio/), parole (text/),
                  fusione (fusion/), LLM e harness (llm/), riscontro (factcheck/), uscite (export/),
                  connettori (connectors/), profili (profiles.py), server (server/)
ui/               GUI (React), pagina HTML (src/report), renderer delle esportazioni (src/export),
                  pagina del telefono e Argus Lite (src/mobile, src/lite)
mobile/           app Flutter
connectors/       estensione del browser, audiocap (C#)
e2e/, tests/      prove
docs/             piano, diario dei task
```

## Limiti, detti chiaramente

- La ricerca sull'inganno dal comportamento dà segnali deboli e poco trasferibili tra persone e
  contesti; nessun numero mostrato è una probabilità misurata.
- Chi legge un testo preparato o è allenato a parlare in pubblico mostra pochi segni anche quando il
  contenuto è falso: lì conta il riscontro sul contenuto, non il volto.
- Le micro-espressioni a 25–30 fotogrammi al secondo e il battito da video compresso sono indicativi.
