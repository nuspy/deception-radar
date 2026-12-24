import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np

# 1) micro: peaks
from radar.osint import micro
series = np.array([0.1, 0.2, 0.9, 0.3, 0.1, 0.2, 0.8, 0.2, 0.1] * 3)
peaks = micro._peaks(series, threshold=0.3, min_dur=0.05, max_dur=1.0)
print("micro peaks:", peaks)

# 2) vstress: filler count su audio sintetico (pausa + suono debole)
from radar.osint import vstress
rng = np.random.default_rng(0)
sr = 16000
audio = (0.05 * rng.standard_normal(sr * 2)).astype(np.float32)
# pausa di 0.6s
audio[int(0.5 * sr):int(1.1 * sr)] = 0.001
n = int(0.3 * sr)
audio[int(1.1 * sr):int(1.4 * sr)] += (0.02 * rng.standard_normal(n)).astype(np.float32)
print("vstress fillers:", vstress._filler_count(audio))
q = vstress.prosody_quality = None
from radar.audio import prosody
print("vstress quality keys:", sorted(prosody.quality(audio).keys()))

# 3) gait: stride series su obs sintetici
from radar.osint import gait
obs = []
for i in range(40):
    p = np.zeros((33, 2))
    p[11] = [0.4, 0.3]; p[12] = [0.6, 0.3]
    p[23] = [0.45, 0.55]; p[24] = [0.55, 0.55]
    p[25] = [0.42, 0.75]; p[26] = [0.58, 0.75]
    p[27] = [0.42 + 0.03 * np.sin(i / 2), 0.95]; p[28] = [0.58 - 0.03 * np.sin(i / 2), 0.95]
    p[0] = [0.5, 0.15]
    obs.append({"p": p, "vis": np.ones(33), "w": 0.2})
st = gait._stride_series(obs)
print("gait stride:", st)

# 4) geoimg: sky fraction e season
from radar.osint import geoimg
img = np.full((300, 300, 3), (200, 150, 80), np.uint8)  # cielo blu
sky = geoimg._sky_fraction(img)
print("geoimg sky:", {k: round(v, 2) for k, v in sky.items()})
print("geoimg season:", geoimg._season_match(12), geoimg._season_match(7))

# 5) screen: detect su immagine sintetica con "finestra"
from radar.osint import screen
img = np.full((600, 800, 3), 250, np.uint8)
cv_img = img.copy()
import cv2
cv2.rectangle(cv_img, (100, 100), (400, 400), (30, 30, 30), -1)
wins = screen._detect_windows(cv_img)
print("screen windows:", len(wins))
clock = screen._detect_clock(cv_img)
print("screen clock:", clock)
taskbar = screen._detect_taskbar(cv_img)
print("screen taskbar:", taskbar is not None)

# 6) docscan: detect fields su rettangoli
from radar.osint import docscan
img = np.full((600, 800, 3), 255, np.uint8)
import cv2
cv2.line(img, (100, 200), (700, 200), (0, 0, 0), 2)
cv2.rectangle(img, (100, 300), (400, 360), (0, 0, 0), 2)
fields = docscan._detect_fields(img)
print("docscan fields:", len(fields))
stamps = docscan._detect_stamps(img)
print("docscan stamps:", len(stamps))
