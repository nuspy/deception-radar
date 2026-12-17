"""Processo di lettura labiale per un modello: `python -m radar.lipread.worker <lingua> [--cpu]`.

Carica il modello di terze parti da `third_party/` (il suo codice, con la sua licenza) e poi legge
richieste JSON, una per riga, da stdin:

    {"id": "...", "video": "percorso", "times": [t, ...], "points": [[[x, y] × 4] | null, ...]}

`times` sono istanti a 25 fotogrammi al secondo; `points` per ogni istante i quattro punti che il
modello si aspetta (occhio destro, occhio sinistro, punta del naso, centro della bocca, in pixel)
oppure null se il volto lì non c'è. Risponde con una riga JSON {"id", "text", "seconds"}.
"""
from __future__ import annotations

import importlib.util
import json
import sys
import time
import types
from pathlib import Path

import numpy as np


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def frames_at(video: str, times: list[float]) -> np.ndarray:
    """I fotogrammi RGB più vicini agli istanti chiesti (in ordine)."""
    import av
    out: list[np.ndarray | None] = [None] * len(times)
    with av.open(video) as c:
        st = c.streams.video[0]
        st.thread_type = "AUTO"
        c.seek(int(max(0.0, times[0] - 1.0) / st.time_base), stream=st, backward=True)
        k = 0
        prev = None
        for fr in c.decode(st):
            t = float(fr.pts * st.time_base) if fr.pts is not None else 0.0
            img = None
            while k < len(times) and t >= times[k]:
                # il fotogramma più vicino tra quello prima e questo
                if prev is not None and abs(prev[0] - times[k]) < abs(t - times[k]):
                    out[k] = prev[1]
                else:
                    img = img if img is not None else fr.to_ndarray(format="rgb24")
                    out[k] = img
                k += 1
            if k >= len(times):
                break
            prev = (t, img if img is not None else fr.to_ndarray(format="rgb24"))
        while k < len(times) and prev is not None:
            out[k] = prev[1]
            k += 1
    first = next((x for x in out if x is not None), None)
    if first is None:
        raise RuntimeError("no frames decoded")
    return np.stack([x if x is not None else first for x in out])


class Reader:
    """Un modello caricato. Tutti i modelli usano il codice di mpc001 (ESPnet, ResNet-Conformer): quelli
    di KAIST hanno la stessa architettura, cambiano solo pesi e vocabolario (unigram1000)."""

    def __init__(self, lang: str, device: str) -> None:
        from radar.lipread import MODELS, MULTI
        m = MODELS[lang]
        self.device = device
        sys.path.insert(0, str(MULTI))
        import torch
        self.torch = torch
        vp = _load(MULTI / "pipelines" / "detectors" / "mediapipe" / "video_process.py", "argus_video_process")
        self.crop = vp.VideoProcess(convert_gray=True)
        from pipelines.data.transforms import VideoTransform
        from pipelines.model import AVSR
        self.transform = VideoTransform(speed_rate=1)
        en = MODELS["en"]
        conf = MULTI / en["conf"]
        if m["backend"] == "mpc":
            self.avsr = AVSR("video", str(MULTI / m["model"]), str(conf), None, None, 0.0, 0.1, 0.0, 40, device)
            return
        # KAIST: stessa architettura; la configurazione dell'inglese con il vocabolario della lingua
        from espnet.nets.pytorch_backend.e2e_asr_transformer import E2E
        from pipelines.model import get_beam_search_decoder
        args = json.loads(conf.read_text(encoding="utf-8"))
        args = args if isinstance(args, dict) else args[2]
        args["ctc_type"] = "builtin"
        units = (Path(m["repo"]) / (m["spm"] + "_units.txt")).read_text(encoding="utf-8").splitlines()
        token_list = ["<blank>"] + [u.split()[0] for u in units] + ["<eos>"]
        avsr = AVSR.__new__(AVSR)
        torch.nn.Module.__init__(avsr)
        avsr.device = device
        avsr.token_list = token_list
        avsr.odim = len(token_list)
        avsr.model = E2E(avsr.odim, types.SimpleNamespace(**args))
        avsr.model.load_state_dict(torch.load(Path(m["repo"]) / m["model"], map_location="cpu"))
        avsr.model.to(device).eval()
        avsr.beam_search = get_beam_search_decoder(avsr.model, token_list, None, None, 0.0, 0.1, 0.0, 40)
        avsr.beam_search.to(device).eval()
        self.avsr = avsr

    def read(self, video: str, times: list[float], points: list) -> str:
        frames = frames_at(video, times)
        lms = [None if p is None else np.array(p, dtype=np.float32) for p in points]
        seq = self.crop(frames, lms)
        if seq is None:
            return ""
        data = self.transform(self.torch.tensor(seq))
        return clean(self.avsr.infer(data))


def clean(text: str) -> str:
    """I vocabolari dei modelli KAIST non hanno maiuscole né apostrofo: al loro posto c'è <unk>.
    Tra due lettere è un apostrofo («dall<unk>applicazione»), altrove si toglie."""
    import re
    text = re.sub(r"(?<=\w)<unk>(?=\w)", "'", text)
    text = text.replace("<unk>", "")
    return re.sub(r"\s+", " ", text).strip()


def main() -> int:
    lang = sys.argv[1]
    device = "cpu" if "--cpu" in sys.argv else "cuda:0"
    t0 = time.perf_counter()
    reader = Reader(lang, device)
    print(json.dumps({"ready": True, "lang": lang, "seconds": round(time.perf_counter() - t0, 1)}), flush=True)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        req = json.loads(line)
        t1 = time.perf_counter()
        try:
            text = reader.read(req["video"], req["times"], req["points"])
            res = {"id": req.get("id"), "text": text}
        except Exception as e:  # noqa: BLE001 - una richiesta che fallisce non ferma il processo
            res = {"id": req.get("id"), "text": "", "error": f"{type(e).__name__}: {e}"}
        res["seconds"] = round(time.perf_counter() - t1, 2)
        print(json.dumps(res, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
