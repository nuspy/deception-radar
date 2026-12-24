"""Kit OSINT: gli strumenti di verifica che stanno accanto al radar, con le stesse uscite.

Ogni strumento è un modulo con `run(case, job) -> dict`: riceve un «caso» (i file caricati e le
opzioni) e ritorna un risultato con la stessa forma per tutti (stato, segnali, prove, sovrapposizioni
sul video, scene 3D), che la GUI, la pagina HTML e i video disegnano allo stesso modo.
"""
from __future__ import annotations

# id -> (titolo, modulo)
TOOLS = {
    "shred": ("Shredded pages", "shred"),
    "damaged": ("Damaged writing", "damaged"),
    "where": ("Where & when", "where"),
    "meta": ("Metadata", "meta"),
    "reverse": ("Image provenance", "reverse"),
    "forensics": ("Media forensics", "forensics"),
    "ocr": ("Signs & plates", "ocr"),
    "faces": ("Face cross-reference", "faces"),
    "pen": ("Pen trajectory", "pen_recon"),
    "fingers": ("Keyboard fingers", "fingers"),
    "keysound": ("Keyboard sounds", "keysound"),
    "body": ("Body language", "body"),
    "micro": ("Microexpressions", "micro"),
    "vstress": ("Voice stress", "vstress"),
    "gait": ("Gait analysis", "gait"),
    "screen": ("Screen forensics", "screen"),
    "docscan": ("Document layout", "docscan"),
    "geoimg": ("Image geo-check", "geoimg"),
}

NOTE = ("Automated indications for a human review, not evidence. Check every finding on the original "
        "material before drawing a conclusion.")
