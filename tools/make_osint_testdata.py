"""Materiale di prova del kit OSINT, con la risposta nota: testdata/osint/."""
from __future__ import annotations

import datetime as dt
import subprocess
import sys
import wave
from pathlib import Path

import cv2
import numpy as np
import piexif
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = ROOT / "testdata" / "osint"
TEXT = ["ARGUS LOGISTICS  -  INTERNAL MEMO", "Delivery schedule for the northern warehouse",
        "The second truck leaves on Thursday at seven", "Contact the dispatcher before loading pallets",
        "Invoice number 48213 is still unpaid", "Please archive this page after reading it",
        "Signed by the operations manager", "Copies must not leave the building"]
PLATES = Path(r"E:\Projects\Segitsunk\app\assets\selftest")


def font(size, bold=False):
    return ImageFont.truetype("arialbd.ttf" if bold else "arial.ttf", size)


def shred(n=14):
    page = Image.new("RGB", (980, 700), (250, 250, 248))
    d = ImageDraw.Draw(page)
    for i, line in enumerate(TEXT):
        d.text((45, 50 + i * 78), line, font=font(38), fill=(20, 20, 25))
    a = np.asarray(page)[:, :, ::-1]
    rng = np.random.default_rng(7)
    canvas = np.full((900, n * 120 + 40, 3), (45, 60, 40), np.uint8)
    w = a.shape[1] // n
    for slot, i in enumerate(rng.permutation(n)):
        s = a[:, i * w:(i + 1) * w].copy()
        if i in (3, 9):
            s = s[::-1, ::-1].copy()
        pad = np.zeros((900, 120, 3), np.uint8)
        mask = np.zeros((900, 120), np.uint8)
        x = (120 - w) // 2
        pad[97:803] = cv2.copyMakeBorder(s, 3, 3, x, 120 - x - w, cv2.BORDER_REPLICATE)  # niente orlo nero finto
        mask[100:800, x:x + w] = 255
        M = cv2.getRotationMatrix2D((60, 450), float(rng.uniform(-2.5, 2.5)), 1)
        pad = cv2.warpAffine(pad, M, (120, 900), flags=cv2.INTER_CUBIC)
        mask = cv2.warpAffine(mask, M, (120, 900), flags=cv2.INTER_NEAREST)
        roi = canvas[:, 20 + slot * 120:20 + slot * 120 + 120]
        roi[mask > 0] = pad[mask > 0]
    cv2.imwrite(str(OUT / "shred_strips.png"), canvas)


def frame(t: float) -> np.ndarray:
    cap = cv2.VideoCapture(str(ROOT / "testdata" / "clip60.mp4"))
    cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
    ok, img = cap.read()
    cap.release()
    assert ok
    return img


def gps_photo():
    img = Image.fromarray(frame(5)[:, :, ::-1])
    exif = {"0th": {piexif.ImageIFD.Make: b"TestCam", piexif.ImageIFD.Model: b"One",
                    piexif.ImageIFD.Software: b"Adobe Photoshop 25", piexif.ImageIFD.DateTime: b"2026:06:02 10:00:00"},
            "Exif": {piexif.ExifIFD.DateTimeOriginal: b"2026:06:01 14:30:00"},
            "GPS": {piexif.GPSIFD.GPSLatitudeRef: b"N", piexif.GPSIFD.GPSLatitude: ((47, 1), (29, 1), (50, 1)),
                    piexif.GPSIFD.GPSLongitudeRef: b"E", piexif.GPSIFD.GPSLongitude: ((19, 1), (2, 1), (24, 1))}}
    img.save(OUT / "photo_gps.jpg", quality=92, exif=piexif.dump(exif))


def cloned():
    rng = np.random.default_rng(3)
    base = cv2.GaussianBlur(rng.integers(0, 255, (600, 900, 3), np.uint8).astype(np.float32), (0, 0), 3)
    base = cv2.normalize(base, None, 30, 220, cv2.NORM_MINMAX).astype(np.uint8)
    base[320:500, 540:780] = base[60:240, 80:320]
    cv2.imwrite(str(OUT / "cloned.png"), base)


def faces():
    """Il volto di chi parla nel video di prova, come foto di riferimento."""
    from radar.osint import common as cm
    a = frame(8)
    f = max(cm.faces_in(a, embed=False), key=lambda f: f["box"][2] - f["box"][0])
    cv2.imwrite(str(OUT / "reference.jpg"), cv2.resize(cm.crop(a, f["box"], 0.5), (360, 360)))


def plate_image() -> np.ndarray:
    """Una targa di prova di NeBuntesd."""
    return cv2.resize(cv2.imread(str(PLATES / "plate_01_KRZ512.png")), (260, 67))


def damaged():
    """Un biglietto sbiadito, con una macchia, ombra e un po' sfocato."""
    page = Image.new("RGB", (900, 360), (232, 225, 205))
    d = ImageDraw.Draw(page)
    for i, line in enumerate(["Meet me at the old harbour", "Tuesday evening, gate number 7", "Bring the blue folder"]):
        d.text((60, 50 + i * 95), line, font=font(48), fill=(150, 138, 126))
    a = np.asarray(page)[:, :, ::-1].astype(np.float32)
    a *= np.linspace(1.0, 0.55, a.shape[1])[None, :, None]
    stain = np.zeros(a.shape[:2], np.float32)
    cv2.ellipse(stain, (560, 180), (170, 90), 20, 0, 360, 1.0, -1)
    stain = cv2.GaussianBlur(stain, (0, 0), 14)[..., None]
    a = a * (1 - 0.45 * stain) + np.array([30, 80, 150], np.float32) * 0.45 * stain
    a = cv2.GaussianBlur(a, (0, 0), 1.3) + np.random.default_rng(5).normal(0, 5, a.shape)
    cv2.imwrite(str(OUT / "damaged.png"), np.clip(a, 0, 255).astype(np.uint8))


def flights(sr=16000, seconds=90):
    """Tre sorvoli visti da 47.52 N 19.08 E; la registrazione comincia alle 14:20:00 UTC del 1/6/2026."""
    from radar.osint.sound import C, doppler_model
    here = (47.52, 19.08)
    kx = 111320 * np.cos(np.radians(here[0]))
    t0 = dt.datetime(2026, 6, 1, 14, 20, 0, tzinfo=dt.timezone.utc).timestamp()
    # (nome, velocità m/s, rotta gradi, distanza laterale m, quota m, istante del passaggio, tono Hz)
    passes = [("AAA111", 90.0, 90.0, 500.0, 400.0, 15.0, 420.0), ("BBB222", 120.0, 200.0, 900.0, 700.0, 45.0, 260.0),
              ("CCC333", 75.0, 320.0, 350.0, 300.0, 72.0, 610.0)]
    t = np.arange(seconds * sr) / sr
    rng = np.random.default_rng(2)
    sig = 0.02 * rng.standard_normal(len(t))
    rows = ["time,lat,lon,alt,callsign"]

    def route(name, v, head, side, alt, tc, when0):
        h = np.radians(head)
        along = np.array([np.sin(h), np.cos(h)])
        across = np.array([np.cos(h), -np.sin(h)])
        for s in range(-90, 91, 4):
            x, y = across * side + along * v * s
            rows.append(f"{when0 + tc + s:.0f},{here[0] + y / 111320:.6f},{here[1] + x / kx:.6f},{alt:.0f},{name}")

    for name, v, head, side, alt, tc, f0 in passes:
        d = float(np.hypot(side, alt))
        phase = 2 * np.pi * np.cumsum(doppler_model([f0, v, d, tc], t)) / sr
        te = t - d / C - tc
        amp = np.clip(d / np.sqrt(d ** 2 + (v * te) ** 2), 0, 1) ** 2 * (np.abs(te) < 13)
        sig += amp * 0.35 * np.sin(phase)
        route(name, v, head, side, alt, tc, t0)
    for k in range(25):  # traffico che non c'entra
        route(f"NOISE{k:02d}", float(rng.uniform(70, 240)), float(rng.uniform(0, 360)), float(rng.uniform(-12000, 12000)),
              float(rng.uniform(300, 9000)), float(rng.uniform(-3000, 3000)), t0)
    with wave.open(str(OUT / "three_flybys.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(sig, -1, 1) * 32000).astype(np.int16).tobytes())
    (OUT / "three_tracks.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")


def overlap(sr=16000, seconds=60):
    """Tre aerei che si sentono insieme, ciascuno con le armoniche."""
    from radar.osint.sound import C, doppler_model
    t = np.arange(seconds * sr) / sr
    sig = 0.02 * np.random.default_rng(4).standard_normal(len(t))
    for f0, v, d, tc in ((180.0, 85.0, 600.0, 24.0), (430.0, 110.0, 800.0, 30.0), (670.0, 70.0, 450.0, 36.0)):
        phase = 2 * np.pi * np.cumsum(doppler_model([f0, v, d, tc], t)) / sr
        amp = d / np.sqrt(d ** 2 + (v * (t - d / C - tc)) ** 2)
        sig += amp * (0.2 * np.sin(phase) + 0.07 * np.sin(2 * phase) + 0.03 * np.sin(3 * phase))
    with wave.open(str(OUT / "overlap.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(sig, -1, 1) * 32000).astype(np.int16).tobytes())


def street(seconds=30, fps=10, sr=16000):
    """Video con un cartello, una targa e il rumore di un sorvolo (80 m/s, minimo 600 m, a 12 s)."""
    base = np.full((720, 1280, 3), (150, 140, 130), np.uint8)
    base[430:] = (70, 72, 75)
    sign = Image.new("RGB", (520, 130), (20, 90, 40))
    ImageDraw.Draw(sign).text((40, 35), "PHARMACY CENTRAL", font=font(46, True), fill=(255, 255, 255))
    base[80:210, 120:640] = np.asarray(sign)[:, :, ::-1]
    car = np.full((250, 520, 3), (40, 40, 160), np.uint8)
    cv2.circle(car, (90, 230), 45, (20, 20, 20), -1)
    cv2.circle(car, (430, 230), 45, (20, 20, 20), -1)
    car[110:177, 130:390] = plate_image()
    silent = OUT / "street_silent.mp4"
    vw = cv2.VideoWriter(str(silent), cv2.VideoWriter_fourcc(*"mp4v"), fps, (1280, 720))
    for i in range(seconds * fps):
        img = base.copy()
        x = 500 + int(120 * np.sin(i / (seconds * fps) * 3))
        img[420:670, x:x + 520] = car
        vw.write(img)
    vw.release()
    from radar.osint.sound import C, doppler_model
    t = np.arange(seconds * sr) / sr
    phase = 2 * np.pi * np.cumsum(doppler_model([400.0, 80.0, 600.0, 12.0], t)) / sr
    te = t - 600 / C - 12
    amp = 600 / np.sqrt(600 ** 2 + (80 * te) ** 2)
    rng = np.random.default_rng(1)
    sig = amp * (0.35 * np.sin(phase) + 0.12 * np.sin(2 * phase)) + 0.02 * rng.standard_normal(len(t))
    with wave.open(str(OUT / "flyby.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(sig, -1, 1) * 32000).astype(np.int16).tobytes())
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(silent), "-i", str(OUT / "flyby.wav"), "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(OUT / "street.mp4")], check=True)
    silent.unlink()
    # traccia di volo: verso est a 80 m/s, a 300 m di quota, su 47.5 N 19.0 E quando t = 12 s
    t0 = dt.datetime(2026, 6, 1, 10, 0, 0, tzinfo=dt.timezone.utc).timestamp()
    rows = ["time,lat,lon,alt,callsign"]
    for s in range(-30, 61, 5):
        lon = 19.0 + 80 * (s - 12) / (111320 * np.cos(np.radians(47.5)))
        rows.append(f"{t0 + s:.0f},47.5,{lon:.6f},300,TEST123")
    (OUT / "tracks.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    shred()
    gps_photo()
    cloned()
    faces()
    damaged()
    street()
    flights()
    overlap()
    print("fatto:", ", ".join(sorted(p.name for p in OUT.iterdir())))
