"""NEON DASH — бесконечный раннер в духе Subway Surfers.

Вся графика и звук генерируются кодом (внешних файлов нет), поэтому игра
собирается в один .exe. Управление: ← → смена линии, ↑ прыжок, ↓ кувырок,
Esc пауза, M звук, F11 полный экран. Мышью — свайпы.
"""
from __future__ import annotations

import array
import json
import math
import os
import random
import sys
import threading
from pathlib import Path

import pygame

# ----------------------------------------------------------------- константы
W, H = 1280, 720
HY = 230            # линия горизонта (y на экране)
CAMH = 4.2          # высота камеры
F = 520.0           # фокусное расстояние
LANE_W = 2.6        # ширина линии
PZ = 5.6            # расстояние от камеры до игрока
ZC = 1.0            # ближняя плоскость отсечения
ZFAR = 150.0
GRAV, JUMP_V = 36.0, 12.6
RATE = 22050
LAMP_SP = 14.0
GANTRY_SP = 42.0

FOG = (240, 128, 124)
GROUND, SIDEW, BED, SLEEP = (26, 18, 44), (62, 46, 92), (46, 38, 68), (92, 64, 76)
GOLD = (255, 205, 60)

OUTFITS = [
    dict(name="Неон", top=(255, 64, 170), accent=(0, 226, 255), pants=(40, 40, 72), cost=0),
    dict(name="Закат", top=(255, 140, 40), accent=(255, 226, 110), pants=(66, 38, 74), cost=100),
    dict(name="Матрица", top=(34, 190, 120), accent=(210, 255, 120), pants=(20, 52, 54), cost=250),
    dict(name="Лёд", top=(90, 150, 255), accent=(255, 255, 255), pants=(40, 60, 112), cost=400),
    dict(name="Тень", top=(60, 60, 88), accent=(255, 60, 90), pants=(24, 24, 38), cost=600),
]
GUARD = dict(skin=(230, 180, 140), hair=(30, 24, 24), top=(46, 78, 160), accent=(24, 34, 90),
             pants=(26, 32, 72), shoe=(30, 30, 36), scarf=False, pack=False)
TRAIN_COLORS = [((206, 60, 84), (255, 222, 90)), ((58, 118, 214), (255, 255, 255)),
                ((40, 170, 150), (255, 92, 160)), ((238, 150, 44), (40, 40, 76)),
                ((122, 82, 204), (120, 255, 232))]
WIN_COLS = [(255, 214, 130), (255, 190, 100), (130, 230, 255), (255, 120, 200)]
NEON_COLS = [(255, 60, 190), (0, 226, 255), (170, 110, 255), (255, 170, 60)]


# ----------------------------------------------------------------- утилиты
def clamp(v, a, b):
    return a if v < a else b if v > b else v


def lerp(a, b, t):
    return a + (b - a) * t


def mix(c1, c2, t):
    t = clamp(t, 0.0, 1.0)
    return (int(c1[0] + (c2[0] - c1[0]) * t), int(c1[1] + (c2[1] - c1[1]) * t),
            int(c1[2] + (c2[2] - c1[2]) * t))


def shade(c, k):
    return (clamp(int(c[0] * k), 0, 255), clamp(int(c[1] * k), 0, 255), clamp(int(c[2] * k), 0, 255))


def fogt(z):
    return clamp((z - 10.0) / (ZFAR - 10.0), 0.0, 1.0) ** 0.85


def fog(c, z):
    return mix(c, FOG, fogt(z))


def save_file():
    base = os.environ.get("APPDATA") or str(Path.home() / ".local" / "share")
    d = Path(base) / "NeonDash"
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return d / "save.json"


# ----------------------------------------------------------------- звук
class Audio:
    def __init__(self, muted=False):
        self.ok = False
        self.muted = muted
        self.sfx = {}
        self.music = None
        self.music_playing = False
        try:
            pygame.mixer.init(RATE, -16, 1, 512)
            self.ok = True
        except Exception:
            return
        try:
            self._build_sfx()
        except Exception:
            self.ok = False
            return
        threading.Thread(target=self._build_music, daemon=True).start()

    @staticmethod
    def _sound(samples):
        a = array.array("h", (int(clamp(v, -1, 1) * 30000) for v in samples))
        return pygame.mixer.Sound(buffer=a.tobytes())

    @staticmethod
    def _tone(freq, dur, vol=0.5, decay=6.0, f2=None, harm=0.0):
        n = int(RATE * dur)
        out, ph = [], 0.0
        for i in range(n):
            f = freq if f2 is None else freq + (f2 - freq) * (i / n)
            ph += 2 * math.pi * f / RATE
            v = math.sin(ph) + harm * math.sin(2 * ph)
            out.append(v * vol * math.exp(-decay * i / RATE) * min(1.0, i / 60))
        return out

    @staticmethod
    def _noise(dur, vol=0.4, decay=10.0, smooth=0.5):
        n = int(RATE * dur)
        out, last = [], 0.0
        for i in range(n):
            last = last * smooth + random.uniform(-1, 1) * (1 - smooth)
            out.append(last * vol * math.exp(-decay * i / RATE))
        return out

    @staticmethod
    def _cat(*parts):
        out = []
        for p in parts:
            out.extend(p)
        return out

    @staticmethod
    def _mixl(a, b):
        n = max(len(a), len(b))
        a = a + [0.0] * (n - len(a))
        b = b + [0.0] * (n - len(b))
        return [x + y for x, y in zip(a, b)]

    def _build_sfx(self):
        t, nz, cat = self._tone, self._noise, self._cat
        self.sfx["coin"] = self._sound(cat(t(988, 0.05, 0.35, 2), t(1319, 0.2, 0.35, 9)))
        self.sfx["jump"] = self._sound(t(260, 0.2, 0.4, 7, f2=640, harm=0.2))
        self.sfx["roll"] = self._sound(nz(0.22, 0.5, 9, 0.7))
        self.sfx["swipe"] = self._sound(nz(0.09, 0.35, 18, 0.55))
        self.sfx["hit"] = self._sound(self._mixl(nz(0.45, 0.8, 7, 0.8), t(110, 0.45, 0.7, 8, f2=50)))
        self.sfx["power"] = self._sound(cat(t(523, 0.07, 0.35, 3), t(659, 0.07, 0.35, 3),
                                            t(784, 0.07, 0.35, 3), t(1047, 0.25, 0.35, 7)))
        self.sfx["pop"] = self._sound(t(900, 0.18, 0.5, 14, f2=180))
        self.sfx["click"] = self._sound(t(700, 0.04, 0.35, 30))
        self.sfx["beep"] = self._sound(t(440, 0.12, 0.4, 8, harm=0.3))
        self.sfx["go"] = self._sound(t(880, 0.3, 0.4, 6, harm=0.3))
        self.sfx["over"] = self._sound(cat(t(440, 0.18, 0.4, 5), t(349, 0.18, 0.4, 5), t(262, 0.5, 0.4, 4)))
        self.sfx["buy"] = self._sound(cat(t(784, 0.06, 0.35, 4), t(1047, 0.06, 0.35, 4), t(1568, 0.25, 0.35, 8)))

    def _build_music(self):
        try:
            bpm = 112
            ns = int(60 / bpm / 4 * RATE)
            chords = [(110.0, [220.0, 261.63, 329.63, 440.0]), (87.31, [174.61, 220.0, 261.63, 349.23]),
                      (130.81, [261.63, 329.63, 392.0, 523.25]), (98.0, [196.0, 246.94, 293.66, 392.0])]
            buf = [0.0] * (ns * 64)
            cache = {}

            def note(freq, n, vol, decay, harm):
                key = (freq, n, vol, decay, harm)
                if key not in cache:
                    ph, w = 0.0, []
                    for i in range(n):
                        ph += 2 * math.pi * freq / RATE
                        v = math.sin(ph) + harm * math.sin(2 * ph) + harm * 0.5 * math.sin(3 * ph)
                        w.append(v * vol * math.exp(-decay * i / RATE) * min(1.0, i / 40))
                    cache[key] = w
                return cache[key]

            kick = []
            ph = 0.0
            for i in range(int(RATE * 0.16)):
                f = 130 - 85 * (i / (RATE * 0.16))
                ph += 2 * math.pi * f / RATE
                kick.append(math.sin(ph) * 0.55 * math.exp(-18 * i / RATE))
            hat = self._noise(0.05, 0.12, 60, 0.1)
            pat = [0, 1, 2, 3, 2, 1, 2, 3]
            for bar in range(4):
                bass, arp = chords[bar]
                for st in range(16):
                    i0 = (bar * 16 + st) * ns
                    waves = []
                    if st % 2 == 0:
                        waves.append(note(bass * (2 if st % 8 == 6 else 1), ns * 2, 0.22, 4.0, 0.6))
                    waves.append(note(arp[pat[st % 8]], ns, 0.07, 9.0, 0.5))
                    if st % 4 == 0:
                        waves.append(kick)
                    if st % 4 == 2:
                        waves.append(hat)
                    for w in waves:
                        end = min(len(buf), i0 + len(w))
                        for k in range(end - i0):
                            buf[i0 + k] += w[k]
            self.music = self._sound(buf)
            self.music.set_volume(0.35)
        except Exception:
            self.music = None

    def update(self):
        if self.ok and self.music and not self.music_playing:
            self.music_playing = True
            self.music.play(-1)
            self.music.set_volume(0.0 if self.muted else 0.35)

    def play(self, name):
        if self.ok and not self.muted and name in self.sfx:
            self.sfx[name].play()

    def toggle(self):
        self.muted = not self.muted
        if self.ok and self.music:
            self.music.set_volume(0.0 if self.muted else 0.35)


# ----------------------------------------------------------------- рисование персонажа и значков
def limb(surf, col, p0, p1, w):
    w = max(1, int(w))
    pygame.draw.line(surf, col, p0, p1, w)
    pygame.draw.circle(surf, col, p0, w // 2)
    pygame.draw.circle(surf, col, p1, w // 2)


def draw_runner(surf, sx, sy, s, pal, t, mode="run", lean=0.0, roll_ang=0.0, dizzy=False):
    """Рисует бегуна со спины. (sx, sy) — точка под ногами, s — пикселей на единицу мира."""
    def X(x, y=0.0):
        return sx + (x + lean * 0.16 * max(0.0, y - 0.7)) * s

    def Y(y):
        return sy - y * s

    dark = shade(pal["top"], 0.62)
    outline = (18, 10, 36)
    if mode in ("roll", "crash"):
        a = roll_ang
        cx, cy = X(0, 0.4), Y(0.42)
        pygame.draw.circle(surf, outline, (cx, cy), int(0.38 * s) + 2)
        pygame.draw.circle(surf, pal["top"], (cx, cy), int(0.36 * s))
        for da, col, r in ((math.pi * 0.5, pal["shoe"], 0.1), (-math.pi * 0.5, pal["shoe"], 0.1)):
            pygame.draw.ellipse(surf, col, (cx + math.cos(a + da) * 0.36 * s - r * s, cy + math.sin(a + da) * 0.36 * s - r * s * 0.7, 2 * r * s, 1.4 * r * s))
        if pal["pack"]:
            px_, py_ = cx + math.cos(a + math.pi) * 0.3 * s, cy + math.sin(a + math.pi) * 0.3 * s
            pygame.draw.rect(surf, pal["accent"], (px_ - 0.12 * s, py_ - 0.12 * s, 0.24 * s, 0.24 * s), border_radius=int(0.05 * s))
        hx, hy = cx + math.cos(a) * 0.4 * s, cy + math.sin(a) * 0.4 * s
        pygame.draw.circle(surf, outline, (hx, hy), int(0.19 * s) + 2)
        pygame.draw.circle(surf, pal["hair"], (hx, hy), int(0.18 * s))
        pygame.draw.circle(surf, pal["accent"], (hx, hy), int(0.12 * s))
        if dizzy:
            for i in range(3):
                aa = t * 6 + i * 2.09
                pygame.draw.circle(surf, GOLD, (cx + math.cos(aa) * 0.5 * s, Y(1.15) + math.sin(aa) * 0.1 * s), max(2, int(0.06 * s)))
        return

    ph = t * 14.0
    sw = math.sin(ph)
    if mode == "jump":
        bob, foot_l, foot_r, arm_l, arm_r = 0.0, 0.62, 0.26, 0.66, 0.78
    else:
        bob = abs(sw) * 0.07
        foot_l, foot_r = 0.04 + max(0.0, sw) * 0.36, 0.04 + max(0.0, -sw) * 0.36
        arm_l, arm_r = sw * 0.3, -sw * 0.3

    # ноги
    for side, ft in ((-1, foot_l), (1, foot_r)):
        hip = (X(side * 0.15, 0.85), Y(0.86 + bob))
        foot = (X(side * 0.16, ft), Y(ft + 0.07))
        limb(surf, outline, hip, foot, 0.25 * s)
        limb(surf, pal["pants"], hip, foot, 0.2 * s)
        sh = pygame.Rect(0, 0, int(0.3 * s), int(0.15 * s))
        sh.center = (foot[0], foot[1] + 0.03 * s)
        pygame.draw.ellipse(surf, outline, sh.inflate(4, 4))
        pygame.draw.ellipse(surf, pal["shoe"], sh)
        pygame.draw.line(surf, pal["accent"], (sh.left + 3, sh.bottom - 2), (sh.right - 3, sh.bottom - 2), max(2, int(0.035 * s)))

    # торс
    tw, th = 0.64 * s, 0.7 * s
    torso = pygame.Rect(0, 0, int(tw), int(th))
    torso.center = (X(0, 1.15), Y(1.15 + bob))
    pygame.draw.rect(surf, outline, torso.inflate(5, 5), border_radius=int(0.2 * s))
    pygame.draw.rect(surf, pal["top"], torso, border_radius=int(0.18 * s))
    pygame.draw.rect(surf, dark, (torso.x + 3, torso.bottom - int(0.12 * s), torso.w - 6, int(0.1 * s)), border_radius=int(0.04 * s))
    if pal["pack"]:
        pk = pygame.Rect(0, 0, int(0.42 * s), int(0.5 * s))
        pk.center = (torso.centerx, torso.centery - int(0.02 * s))
        pygame.draw.rect(surf, outline, pk.inflate(4, 4), border_radius=int(0.1 * s))
        pygame.draw.rect(surf, pal["accent"], pk, border_radius=int(0.09 * s))
        pygame.draw.rect(surf, shade(pal["accent"], 0.7), (pk.x, pk.y + int(0.17 * s), pk.w, int(0.04 * s)))
        pygame.draw.rect(surf, shade(pal["accent"], 1.0 if mode == "run" else 0.8), (pk.centerx - 2, pk.y + int(0.2 * s), 4, int(0.1 * s)))

    # руки
    for side, off in ((-1, arm_l), (1, arm_r)):
        sh_p = (X(side * 0.34, 1.4), Y(1.4 + bob))
        hand = (X(side * (0.5 if mode == "run" else 0.58), 1.0 + off), Y(1.0 + off + (0.1 if mode == "run" else 0.0)))
        limb(surf, outline, sh_p, hand, 0.2 * s)
        limb(surf, pal["top"], sh_p, hand, 0.15 * s)
        pygame.draw.circle(surf, pal["skin"], hand, max(2, int(0.08 * s)))

    # капюшон, голова
    hood = pygame.Rect(0, 0, int(0.52 * s), int(0.24 * s))
    hood.center = (X(0, 1.52), Y(1.52 + bob))
    pygame.draw.ellipse(surf, dark, hood)
    hc = (X(0, 1.74), Y(1.74 + bob))
    pygame.draw.circle(surf, outline, hc, int(0.215 * s) + 2)
    pygame.draw.circle(surf, pal["hair"], hc, int(0.205 * s))
    cap = pygame.Rect(0, 0, int(0.46 * s), int(0.3 * s))
    cap.center = (hc[0], hc[1] - 0.05 * s)
    pygame.draw.ellipse(surf, pal["accent"], cap)
    pygame.draw.rect(surf, shade(pal["accent"], 0.7), (hc[0] - 0.07 * s, hc[1] + 0.03 * s, 0.14 * s, 0.05 * s), border_radius=2)

    # шарф
    if pal["scarf"]:
        for k, wv in enumerate((0.0, 1.3)):
            wave = math.sin(t * 11 + wv) * 0.14
            p0 = (X(-0.12 + k * 0.1, 1.5), Y(1.5 + bob))
            pts = [p0, (p0[0] + 0.12 * s, p0[1]),
                   (p0[0] + (0.12 + wave) * s + 0.06 * s * lean, p0[1] + (0.34 + k * 0.1) * s),
                   (p0[0] + wave * s, p0[1] + (0.3 + k * 0.1) * s)]
            pygame.draw.polygon(surf, pal["accent"] if k == 0 else shade(pal["accent"], 0.75), pts)


_icon_cache = {}


def draw_badge(surf, kind, x, y, r, t=0.0):
    col = {"magnet": (230, 60, 80), "shield": (60, 130, 255), "x2": (255, 170, 30)}[kind]
    pygame.draw.circle(surf, (14, 8, 34), (x, y), r + 3)
    pygame.draw.circle(surf, col, (x, y), r)
    pygame.draw.circle(surf, shade(col, 1.35), (x, y - r * 0.15), int(r * 0.72))
    pygame.draw.circle(surf, col, (x, y + r * 0.1), int(r * 0.66))
    w = max(2, int(r * 0.22))
    if kind == "magnet":
        rect = pygame.Rect(0, 0, int(r * 0.8), int(r * 0.8))
        rect.center = (x, y + int(r * 0.08))
        pygame.draw.arc(surf, (240, 240, 250), rect, math.pi, 2 * math.pi, w)
        pygame.draw.line(surf, (240, 240, 250), (rect.left + w // 2, rect.centery), (rect.left + w // 2, y - int(r * 0.45)), w)
        pygame.draw.line(surf, (240, 240, 250), (rect.right - w // 2 - 1, rect.centery), (rect.right - w // 2 - 1, y - int(r * 0.45)), w)
    elif kind == "shield":
        pts = [(x - r * 0.42, y - r * 0.4), (x + r * 0.42, y - r * 0.4), (x + r * 0.4, y + r * 0.1),
               (x, y + r * 0.52), (x - r * 0.4, y + r * 0.1)]
        pygame.draw.polygon(surf, (240, 246, 255), pts)
        pygame.draw.polygon(surf, (80, 150, 255), [(x - r * 0.24, y - r * 0.24), (x + r * 0.24, y - r * 0.24),
                                                    (x + r * 0.22, y + r * 0.06), (x, y + r * 0.3), (x - r * 0.22, y + r * 0.06)])
    else:
        f = pygame.font.Font(None, int(r * 1.5))
        img = f.render("x2", True, (255, 255, 255))
        surf.blit(img, img.get_rect(center=(x, y + 1)))


# ----------------------------------------------------------------- мир
class Obs:
    __slots__ = ("kind", "lane", "wz", "length", "box", "col", "accent")

    def __init__(self, kind, lane, wz, length=0.7, col=None, accent=None):
        self.kind, self.lane, self.wz = kind, lane, wz
        cx = lane * LANE_W
        self.col, self.accent = col, accent
        if kind == "train":
            self.length, self.box = length, (cx - 1.05, cx + 1.05, 0.0, 3.2)
        elif kind == "barrier":
            self.length, self.box = 0.7, (cx - 1.2, cx + 1.2, 0.0, 1.05)
        else:
            self.length, self.box = 0.5, (cx - 1.2, cx + 1.2, 1.5, 2.6)


class Coin:
    __slots__ = ("x", "y", "wz", "ph", "pull")

    def __init__(self, x, y, wz):
        self.x, self.y, self.wz, self.ph, self.pull = x, y, wz, random.uniform(0, 6.28), False


class Power:
    __slots__ = ("kind", "x", "wz")

    def __init__(self, kind, x, wz):
        self.kind, self.x, self.wz = kind, x, wz


class Bld:
    __slots__ = ("side", "x0", "x1", "w0", "w1", "h", "col", "lit_f", "lit_s", "sign", "cols_f", "cols_s", "rows")


class Button:
    def __init__(self, label, cx, cy, w, h, cb, col=(255, 64, 170), size=34, icon=None):
        self.label, self.cb, self.col, self.size, self.icon = label, cb, col, size, icon
        self.rect = pygame.Rect(0, 0, w, h)
        self.rect.center = (cx, cy)
        self.k = 0.0

    def update(self, dt, mouse):
        hov = self.rect.collidepoint(mouse)
        self.k += ((1.0 if hov else 0.0) - self.k) * min(1.0, 14 * dt)

    def draw(self, g, surf, pulse=0.0, label=None):
        sc = 1 + 0.05 * self.k + pulse
        r = pygame.Rect(0, 0, int(self.rect.w * sc), int(self.rect.h * sc))
        r.center = self.rect.center
        rad = r.h // 2 if r.w > r.h * 1.3 else r.h // 3
        c = mix(self.col, (255, 255, 255), 0.14 * self.k)
        pygame.draw.rect(surf, shade(self.col, 0.3), r.move(0, 6), border_radius=rad)
        pygame.draw.rect(surf, c, r, border_radius=rad)
        pygame.draw.rect(surf, shade(c, 1.3), (r.x + 5, r.y + 4, r.w - 10, max(4, r.h // 2 - 4)), border_radius=max(2, rad - 4))
        pygame.draw.rect(surf, c, (r.x + 5, r.y + r.h // 2 - 2, r.w - 10, r.h // 2 - 6), border_radius=max(2, rad - 4))
        pygame.draw.rect(surf, shade(self.col, 0.55), r, 2, border_radius=rad)
        if self.icon:
            self.icon(surf, r)
        text = label if label is not None else self.label
        if text:
            g.txt(surf, text, self.size, r.center)


# ----------------------------------------------------------------- игра
class Game:
    def __init__(self, headless=False):
        pygame.init()
        pygame.display.set_caption("Neon Dash")
        flags = pygame.SCALED | pygame.RESIZABLE
        self.screen = pygame.display.set_mode((W, H), flags)
        self.canvas = pygame.Surface((W, H)).convert()
        self.clock = pygame.time.Clock()
        self.fonts, self.tcache = {}, {}
        self.t = 0.0
        self.anim_t = 0.0
        self.data = self.load()
        self.audio = Audio(self.data.get("mute", False))
        self.rows = self._make_rows()
        self.bg = self._make_bg()
        self.sky_far = self._make_skyline(W + 260, 150, (150, 58, 142), None, 3)
        self.sky_near = self._make_skyline(W + 260, 105, (96, 38, 122), (255, 176, 130), 7)
        self.vignette = self._make_vignette()
        self.glow_base = self._make_glow()
        self.glow_cache = {}
        self.shadow_img = self._make_shadow()
        self.dim = pygame.Surface((W, H), pygame.SRCALPHA)
        self.dim.fill((10, 4, 28, 170))
        self.fade_s = pygame.Surface((W, H))
        self.fade_s.fill((8, 4, 24))
        self.fade = 1.0
        self.winds = [[random.uniform(-9, 9), random.uniform(0.4, 7), random.uniform(0, 120)] for _ in range(34)]
        self.preview = self.data["outfit"]
        self.state = "menu"
        self.hint_t = 8.0
        self.over_t = 0.0
        self.new_record = False
        self.swipe = None
        self.build_buttons()
        self.reset_run(demo=True)
        try:
            ic = pygame.Surface((64, 64), pygame.SRCALPHA)
            make_icon(ic, 64)
            pygame.display.set_icon(ic)
        except Exception:
            pass

    # ---- сохранение
    def load(self):
        d = {"best": 0, "coins": 0, "owned": [0], "outfit": 0, "mute": False}
        try:
            d.update(json.loads(save_file().read_text(encoding="utf-8")))
        except Exception:
            pass
        d["owned"] = sorted(set(d.get("owned", [0])) | {0})
        if d["outfit"] not in d["owned"]:
            d["outfit"] = 0
        return d

    def save(self):
        self.data["mute"] = self.audio.muted
        try:
            save_file().write_text(json.dumps(self.data), encoding="utf-8")
        except Exception:
            pass

    # ---- предрасчёты
    def _make_rows(self):
        rows = []
        for y in range(HY + 2, H, 2):
            z = CAMH * F / (y + 1 - HY)
            t = fogt(z)
            rows.append((y, z, F / z, mix(GROUND, FOG, t), mix(SIDEW, FOG, t), mix(BED, FOG, t), mix(SLEEP, FOG, t)))
        return rows

    def _make_bg(self):
        bg = pygame.Surface((W, H))
        stops = [(0.0, (10, 6, 40)), (0.38, (46, 20, 104)), (0.7, (150, 52, 142)), (0.9, (240, 104, 122)), (1.0, FOG)]
        for y in range(HY + 4):
            u = clamp(y / HY, 0, 1)
            for (a, ca), (b, cb) in zip(stops, stops[1:]):
                if a <= u <= b:
                    pygame.draw.line(bg, mix(ca, cb, (u - a) / (b - a)), (0, y), (W, y))
                    break
        pygame.draw.rect(bg, FOG, (0, HY + 2, W, H))
        rnd = random.Random(5)
        for _ in range(110):
            x, y = rnd.randint(0, W), rnd.randint(0, int(HY * 0.55))
            c = rnd.randint(120, 255)
            bg.set_at((x, y), (c, c, min(255, c + 20)))
            if rnd.random() < 0.2:
                bg.set_at((x + 1, y), (c, c, c))
        R = 112
        sun = pygame.Surface((2 * R, 2 * R), pygame.SRCALPHA)
        for y in range(2 * R):
            dy = y - R
            half = math.sqrt(max(0, R * R - dy * dy))
            tt = y / (2 * R)
            if half <= 0:
                continue
            if tt > 0.5:
                u = (tt - 0.5) / 0.5
                if (y % 15) < 2 + u * 11:
                    continue
            pygame.draw.line(sun, mix((255, 244, 140), (255, 64, 160), tt) + (255,), (R - half, y), (R + half, y))
        bg.blit(sun, (W // 2 - R, HY - 40 - R + 20))
        for cx, cy, cw in ((220, 70, 260), (860, 40, 330), (1090, 110, 220), (520, 120, 180)):
            for k in range(3):
                pygame.draw.ellipse(bg, mix((80, 30, 130), (255, 150, 150), 0.25 + k * 0.1),
                                    (cx - cw // 2 + k * 18, cy + k * 5, cw - k * 36, 10 - k * 2))
        return bg

    @staticmethod
    def _make_skyline(width, hmax, col, win, seed):
        rnd = random.Random(seed)
        s = pygame.Surface((width, hmax), pygame.SRCALPHA)
        x = 0
        while x < width:
            bw, bh = rnd.randint(34, 96), rnd.randint(int(hmax * 0.28), hmax)
            pygame.draw.rect(s, col, (x, hmax - bh, bw, bh))
            if rnd.random() < 0.3:
                pygame.draw.rect(s, col, (x + bw // 2 - 1, hmax - bh - 14, 3, 14))
            if win:
                for wy in range(hmax - bh + 8, hmax - 6, 11):
                    for wx in range(x + 6, x + bw - 6, 9):
                        if rnd.random() < 0.28:
                            s.fill(mix(win, col, 0.25), (wx, wy, 3, 4))
            x += bw + rnd.randint(-8, 8)
        return s

    @staticmethod
    def _make_vignette():
        v = pygame.Surface((W, H), pygame.SRCALPHA)
        for i in range(60):
            a = int(110 * (1 - i / 60) ** 2.2)
            pygame.draw.rect(v, (8, 2, 24, a), (i, i, W - 2 * i, H - 2 * i), 1)
        return v

    @staticmethod
    def _make_glow():
        n = 96
        g = pygame.Surface((n, n))
        for r in range(n // 2, 0, -1):
            v = int(255 * (1 - r / (n / 2)) ** 2.0)
            pygame.draw.circle(g, (v, v, v), (n // 2, n // 2), r)
        return g

    @staticmethod
    def _make_shadow():
        n = pygame.Surface((128, 40), pygame.SRCALPHA)
        for i in range(20, 0, -1):
            a = int(150 * (1 - i / 20) ** 0.8)
            pygame.draw.ellipse(n, (6, 2, 20, a), (64 - i * 3.2, 20 - i, i * 6.4, i * 2))
        return n

    def glow(self, surf, x, y, r, col):
        r = int(r)
        if r < 3 or x < -r or x > W + r or y < -r or y > H + r:
            return
        d = max(8, (r * 2 // 8) * 8)
        key = (col, d)
        img = self.glow_cache.get(key)
        if img is None:
            img = pygame.transform.smoothscale(self.glow_base, (d, d))
            img.fill(col, special_flags=pygame.BLEND_RGB_MULT)
            self.glow_cache[key] = img
        surf.blit(img, (x - d // 2, y - d // 2), special_flags=pygame.BLEND_RGB_ADD)

    def font(self, size, bold=True):
        k = (size, bold)
        if k not in self.fonts:
            self.fonts[k] = pygame.font.SysFont("segoeui,arial,helveticaneue,dejavusans", size, bold=bold)
        return self.fonts[k]

    def txt(self, surf, s, size, pos, col=(255, 255, 255), anchor="c", shadow=True, bold=True, sh_col=(12, 6, 34)):
        key = (s, size, col, bold)
        img = self.tcache.get(key)
        if img is None:
            if len(self.tcache) > 500:
                self.tcache.clear()
            img = self.font(size, bold).render(s, True, col)
            self.tcache[key] = img
        names = {"c": "center", "l": "midleft", "r": "midright", "tl": "topleft", "tr": "topright", "bc": "midbottom"}
        r = img.get_rect(**{names[anchor]: pos})
        if shadow:
            k2 = (s, size, sh_col, bold, "sh")
            sh = self.tcache.get(k2)
            if sh is None:
                sh = self.font(size, bold).render(s, True, sh_col)
                self.tcache[k2] = sh
            surf.blit(sh, r.move(0, max(2, size // 14)))
        surf.blit(img, r)
        return r

    # ---- кнопки
    def build_buttons(self):
        B = Button
        mute_icon = lambda s, r: self._icon_sound(s, r)
        self.btns = {
            "play": B("ИГРАТЬ", 250, 345, 330, 92, self.start_run, (255, 64, 170), 44),
            "prev": B("", 92, 520, 64, 64, lambda: self.cycle(-1), (110, 70, 200), 30, lambda s, r: self._arrow(s, r, -1)),
            "next": B("", 408, 520, 64, 64, lambda: self.cycle(1), (110, 70, 200), 30, lambda s, r: self._arrow(s, r, 1)),
            "buy": B("", 250, 604, 250, 56, self.buy, (255, 170, 30), 26),
            "mute": B("", W - 50, H - 50, 60, 60, self.toggle_mute, (70, 60, 150), 20, mute_icon),
            "pause": B("", W - 50, 50, 60, 60, self.pause, (70, 60, 150), 20, self._pause_icon),
            "resume": B("ПРОДОЛЖИТЬ", W // 2, 330, 380, 80, self.resume, (40, 190, 130), 34),
            "pmenu": B("В МЕНЮ", W // 2, 430, 380, 80, self.to_menu, (110, 70, 200), 34),
            "again": B("ЕЩЁ РАЗ", W // 2 - 150, 560, 270, 78, self.start_run, (255, 64, 170), 34),
            "omenu": B("МЕНЮ", W // 2 + 150, 560, 230, 78, self.to_menu, (110, 70, 200), 34),
        }

    def active_buttons(self):
        b = self.btns
        if self.state == "menu":
            lst = [b["play"], b["prev"], b["next"], b["mute"]]
            if self.preview not in self.data["owned"]:
                lst.append(b["buy"])
            return lst
        if self.state in ("play", "countdown"):
            return [b["pause"]]
        if self.state == "pause":
            return [b["resume"], b["pmenu"], b["mute"]]
        if self.state == "over" and self.over_t > 0.5:
            return [b["again"], b["omenu"]]
        return []

    def _icon_sound(self, s, r):
        c = r.center
        pygame.draw.polygon(s, (255, 255, 255), [(c[0] - 14, c[1] - 6), (c[0] - 6, c[1] - 6), (c[0] + 4, c[1] - 14), (c[0] + 4, c[1] + 14), (c[0] - 6, c[1] + 6), (c[0] - 14, c[1] + 6)])
        if self.audio.muted or not self.audio.ok:
            pygame.draw.line(s, (255, 90, 110), (c[0] + 9, c[1] - 9), (c[0] + 21, c[1] + 9), 4)
            pygame.draw.line(s, (255, 90, 110), (c[0] + 21, c[1] - 9), (c[0] + 9, c[1] + 9), 4)
        else:
            pygame.draw.arc(s, (255, 255, 255), (c[0] - 2, c[1] - 12, 22, 24), -1.0, 1.0, 3)
            pygame.draw.arc(s, (255, 255, 255), (c[0] + 4, c[1] - 18, 26, 36), -1.0, 1.0, 3)

    @staticmethod
    def _pause_icon(s, r):
        for dx in (-9, 9):
            pygame.draw.rect(s, (255, 255, 255), (r.centerx + dx - 5, r.centery - 14, 10, 28), border_radius=3)

    @staticmethod
    def _arrow(s, r, d):
        c = r.center
        pygame.draw.polygon(s, (255, 255, 255), [(c[0] - d * 10, c[1] - 16), (c[0] - d * 10, c[1] + 16), (c[0] + d * 12, c[1])])

    # ---- состояния
    def set_state(self, st):
        self.state = st
        self.fade = 0.6

    def start_run(self):
        self.audio.play("click")
        self.preview = self.data["outfit"]
        self.reset_run(demo=False)
        self.set_state("countdown")
        self.cd = 3.0
        self.last_beep = 4

    def pause(self):
        if self.state == "play":
            self.audio.play("click")
            self.set_state("pause")

    def resume(self):
        self.audio.play("click")
        self.state = "countdown"
        self.cd = 2.0
        self.last_beep = 3

    def to_menu(self):
        self.audio.play("click")
        self.preview = self.data["outfit"]
        self.reset_run(demo=True)
        self.set_state("menu")

    def toggle_mute(self):
        self.audio.toggle()
        self.save()

    def cycle(self, d):
        self.audio.play("swipe")
        self.preview = (self.preview + d) % len(OUTFITS)
        if self.preview in self.data["owned"]:
            self.data["outfit"] = self.preview
            self.save()

    def buy(self):
        o = OUTFITS[self.preview]
        if self.data["coins"] >= o["cost"] and self.preview not in self.data["owned"]:
            self.data["coins"] -= o["cost"]
            self.data["owned"].append(self.preview)
            self.data["outfit"] = self.preview
            self.audio.play("buy")
            self.save()
        else:
            self.audio.play("hit")
            self.shake = 8

    def reset_run(self, demo=False):
        self.demo = demo
        self.dist, self.speed = 0.0, (14.0 if demo else 0.0)
        self.lane = self.prev_lane = 0
        self.px = self.py = self.vy = self.lean = 0.0
        self.roll, self.queued_roll = 0.0, False
        self.obs, self.coins, self.powers, self.parts, self.blds = [], [], [], [], []
        self.next_b = [-30.0, -30.0]
        self.train_end = [0.0, 0.0, 0.0]
        self.next_z = 22.0 if demo else 55.0
        self.score, self.run_coins = 0.0, 0
        self.magnet = self.shield_on = self.mult_t = 0.0
        self.stumble = self.invuln = self.guard_t = 0.0
        self.dead, self.crash_t, self.shake, self.cam = False, 0.0, 0.0, 0.0
        self.demo_t = 1.5
        self.cd, self.last_beep = 0.0, 4
        self.flash = 0.0
        self.caught = False
        self.since_power = 0.0
        self.fill_world()

    def fill_world(self):
        while self.next_z < self.dist + 130:
            self.spawn_row()
        for side in (0, 1):
            while self.next_b[side] < self.dist + ZFAR + 30:
                self.spawn_bld(side)

    # ---- генерация
    def spawn_bld(self, side):
        b = Bld()
        depth, width = random.uniform(9, 16), random.uniform(7, 14)
        x_in = 7.4 + random.uniform(0, 3.5)
        sg = -1 if side == 0 else 1
        xa, xb = sg * x_in, sg * (x_in + width)
        b.side, b.x0, b.x1 = sg, min(xa, xb), max(xa, xb)
        b.w0 = self.next_b[side]
        b.w1 = b.w0 + depth
        self.next_b[side] = b.w1 + random.uniform(0.4, 3)
        b.h = random.uniform(14, 44)
        base = random.choice([(34, 26, 78), (44, 30, 92), (26, 34, 84), (52, 28, 82), (30, 40, 96)])
        b.col = base
        b.cols_f, b.cols_s, b.rows = int((width - 1) / 2.4), int((depth - 1) / 2.4), int((b.h - 2) / 3.0)
        b.lit_f = [(c, r, random.randrange(4)) for c in range(b.cols_f) for r in range(b.rows) if random.random() < 0.38]
        b.lit_s = [(c, r, random.randrange(4)) for c in range(b.cols_s) for r in range(b.rows) if random.random() < 0.38]
        b.sign = (random.randrange(4), random.uniform(0.25, 0.7)) if random.random() < 0.4 else None
        self.blds.append(b)

    def spawn_row(self):
        z = self.next_z
        d = clamp(self.dist / 3500.0, 0, 1)
        spacing = 15.5 - 2.5 * d
        lanes = (-1, 0, 1)
        blocked = {l: self.train_end[l + 1] > z for l in lanes}
        plan = {}
        if not self.demo:
            pt, pb, po = 0.10 + 0.16 * d, 0.16 + 0.08 * d, 0.10 + 0.08 * d
            for l in lanes:
                if blocked[l]:
                    continue
                r = random.random()
                if r < pt:
                    plan[l] = "train"
                elif r < pt + pb:
                    plan[l] = "barrier"
                elif r < pt + pb + po:
                    plan[l] = "overhead"
            max_tr = 1 if d < 0.25 else 2
            tr = [l for l in lanes if blocked[l] or plan.get(l) == "train"]
            for l in lanes:
                if len(tr) > max_tr and plan.get(l) == "train":
                    plan[l] = "barrier"
                    tr.remove(l)
        for l, k in plan.items():
            if k == "train":
                ln = random.uniform(10, 22)
                col, acc = random.choice(TRAIN_COLORS)
                self.obs.append(Obs("train", l, z, ln, col, acc))
                self.train_end[l + 1] = z + ln + 7
            else:
                self.obs.append(Obs(k, l, z))
                if k == "barrier" and random.random() < 0.6:
                    for j in range(8):
                        u = j / 7.0
                        self.coins.append(Coin(l * LANE_W, 0.9 + 1.4 * math.sin(math.pi * u), z - 3.5 + j * 1.0))
        free = [l for l in lanes if not blocked[l] and l not in plan]
        coin_lane = None
        if free and random.random() < 0.8:
            coin_lane = random.choice(free)
            for k in range(int((spacing - 4) / 1.7)):
                self.coins.append(Coin(coin_lane * LANE_W, 0.9, z + 2 + k * 1.7))
        self.since_power += spacing
        others = [l for l in free if l != coin_lane]
        if not self.demo and others and self.since_power > 260 and random.random() < 0.18:
            self.powers.append(Power(random.choice(("magnet", "shield", "x2")), random.choice(others) * LANE_W, z + spacing * 0.5))
            self.since_power = 0
        self.next_z = z + spacing

    # ---- управление
    def move(self, d):
        if self.state != "play" or self.dead:
            return
        nl = clamp(self.lane + d, -1, 1)
        if nl != self.lane:
            self.prev_lane, self.lane = self.lane, nl
            self.audio.play("swipe")
            for _ in range(5):
                self.parts.append([self.px, 0.1, self.dist, -d * random.uniform(1, 3), random.uniform(0, 1.5), random.uniform(-1, 1), 0.4, 0.4, (210, 190, 220), 0.07, 6])

    def jump(self):
        if self.state != "play" or self.dead:
            return
        if self.py <= 0.01:
            self.vy, self.roll, self.queued_roll = JUMP_V, 0.0, False
            self.audio.play("jump")
            self.burst(self.px, 0.05, self.dist, (220, 200, 230), 6, 2.2, 1.0, 0.4, 0.08)

    def do_roll(self):
        if self.state != "play" or self.dead:
            return
        if self.py > 0.01:
            self.vy, self.queued_roll = -26.0, True
        elif self.roll <= 0:
            self.roll = 0.65
            self.audio.play("roll")

    def burst(self, x, y, wz, col, n, speed=3.0, up=3.0, life=0.5, size=0.09, grav=9.0):
        for _ in range(n):
            a = random.uniform(0, 6.283)
            sp = random.uniform(0.3, 1) * speed
            self.parts.append([x, y, wz, math.cos(a) * sp, random.uniform(0, 1) * up, math.sin(a) * sp * 0.6,
                               life * random.uniform(0.6, 1.2), life, col, size, grav])

    # ---- события
    def handle(self, e):
        if e.type == pygame.QUIT:
            self.save()
            pygame.quit()
            sys.exit()
        if e.type == pygame.KEYDOWN:
            k = e.key
            if k == pygame.K_F11:
                pygame.display.toggle_fullscreen()
                return
            if k == pygame.K_m:
                self.toggle_mute()
                return
            st = self.state
            if st == "play":
                if k in (pygame.K_LEFT, pygame.K_a):
                    self.move(-1)
                elif k in (pygame.K_RIGHT, pygame.K_d):
                    self.move(1)
                elif k in (pygame.K_UP, pygame.K_w, pygame.K_SPACE):
                    self.jump()
                elif k in (pygame.K_DOWN, pygame.K_s):
                    self.do_roll()
                elif k in (pygame.K_ESCAPE, pygame.K_p):
                    self.pause()
            elif st == "countdown" and k in (pygame.K_ESCAPE, pygame.K_p):
                self.pause_from_countdown()
            elif st == "pause":
                if k in (pygame.K_ESCAPE, pygame.K_p, pygame.K_RETURN, pygame.K_SPACE):
                    self.resume()
            elif st == "menu":
                if k in (pygame.K_RETURN, pygame.K_SPACE):
                    self.start_run()
                elif k in (pygame.K_LEFT, pygame.K_a):
                    self.cycle(-1)
                elif k in (pygame.K_RIGHT, pygame.K_d):
                    self.cycle(1)
                elif k == pygame.K_ESCAPE:
                    self.save()
                    pygame.quit()
                    sys.exit()
            elif st == "over" and self.over_t > 0.5:
                if k in (pygame.K_RETURN, pygame.K_SPACE):
                    self.start_run()
                elif k == pygame.K_ESCAPE:
                    self.to_menu()
        elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
            for b in self.active_buttons():
                if b.rect.collidepoint(e.pos):
                    b.cb()
                    return
            if self.state == "play":
                self.swipe = e.pos
        elif e.type == pygame.MOUSEMOTION and self.swipe and self.state == "play":
            dx, dy = e.pos[0] - self.swipe[0], e.pos[1] - self.swipe[1]
            if math.hypot(dx, dy) > 45:
                if abs(dx) > abs(dy):
                    self.move(1 if dx > 0 else -1)
                elif dy < 0:
                    self.jump()
                else:
                    self.do_roll()
                self.swipe = None
        elif e.type == pygame.MOUSEBUTTONUP:
            self.swipe = None

    def pause_from_countdown(self):
        self.set_state("pause")

    # ---- обновление
    def update(self, dt):
        self.t += dt
        self.fade = max(0.0, self.fade - dt * 2.2)
        self.hint_t = max(0.0, self.hint_t - dt) if self.state == "play" else self.hint_t
        self.shake = max(0.0, self.shake - dt * 30)
        self.flash = max(0.0, self.flash - dt * 2.0)
        self.audio.update()
        mouse = pygame.mouse.get_pos()
        for b in self.active_buttons():
            b.update(dt, mouse)
        st = self.state
        if st == "menu":
            self.update_world(dt)
        elif st == "countdown":
            self.cd -= dt
            n = math.ceil(self.cd)
            if n != self.last_beep and n >= 1:
                self.last_beep = n
                self.audio.play("beep")
            self.anim_t += dt * 0.7
            if self.cd <= 0:
                self.audio.play("go")
                self.state = "play"
        elif st == "play":
            self.update_world(dt)
        elif st == "crash":
            self.update_world(dt)
            self.crash_t += dt
            if self.crash_t > 1.3:
                self.finish_run()
        elif st == "over":
            self.over_t += dt
            self.update_particles(dt)

    def update_particles(self, dt):
        for p in self.parts:
            p[0] += p[3] * dt
            p[1] += p[4] * dt
            p[2] += p[5] * dt
            p[4] -= p[10] * dt
            p[6] -= dt
            if p[1] < 0:
                p[1], p[4] = 0, -p[4] * 0.3
        self.parts = [p for p in self.parts if p[6] > 0]

    def update_world(self, dt):
        d = clamp(self.dist / 3500.0, 0, 1)
        target = 14.0 if self.demo else 17.0 + 14.0 * d
        if self.stumble > 0:
            target *= 0.72
        if self.dead:
            target = 0.0
        self.speed += (target - self.speed) * min(1.0, (5.0 if self.dead else 2.5) * dt)
        self.dist += self.speed * dt
        self.anim_t += dt * (0.55 + self.speed / 24.0)

        if self.demo:
            self.demo_t -= dt
            if self.demo_t <= 0:
                self.demo_t = random.uniform(1.4, 2.8)
                self.prev_lane, self.lane = self.lane, random.choice([l for l in (-1, 0, 1) if l != self.lane])
                if random.random() < 0.4 and self.py <= 0.01:
                    self.vy = JUMP_V

        # игрок
        tx = self.lane * LANE_W
        dx = tx - self.px
        self.px += dx * (1 - math.exp(-17 * dt))
        self.lean += (clamp(dx * 0.5, -1, 1) - self.lean) * min(1.0, 12 * dt)
        if self.py > 0 or self.vy != 0:
            self.vy -= GRAV * dt
            self.py += self.vy * dt
            if self.py <= 0:
                if self.vy < -8 and not self.dead:
                    self.burst(self.px, 0.05, self.dist, (220, 200, 230), 8, 2.5, 1.2, 0.45, 0.09)
                self.py, self.vy = 0.0, 0.0
                if self.queued_roll:
                    self.queued_roll = False
                    self.roll = 0.65
                    self.audio.play("roll")
        if self.roll > 0:
            self.roll -= dt
        if self.py <= 0.01 and not self.dead and self.speed > 3 and random.random() < dt * 30:
            self.parts.append([self.px + random.uniform(-0.2, 0.2), 0.05, self.dist - 0.2, random.uniform(-0.5, 0.5),
                               random.uniform(0.2, 1.0), random.uniform(-1, 0), 0.4, 0.4, (200, 180, 205), 0.07, 2])

        # таймеры
        for name in ("magnet", "mult_t", "invuln", "stumble"):
            setattr(self, name, max(0.0, getattr(self, name) - dt))
        self.guard_t += ((1.0 if self.stumble > 0 else 0.0) - self.guard_t) * min(1.0, 3.5 * dt)
        if not self.dead and not self.demo:
            mult = 2 if self.mult_t > 0 else 1
            self.score += self.speed * dt * mult
            self.collide()
            self.collect(dt)

        # камера
        tcam = self.px * 0.6
        if self.demo:
            tcam += math.sin(self.t * 0.45) * 1.5
        self.cam += (tcam - self.cam) * min(1.0, 6 * dt)

        # мир
        self.fill_world()
        self.obs = [o for o in self.obs if o.wz + o.length > self.dist - 14]
        self.coins = [c for c in self.coins if c.wz > self.dist - 6]
        self.powers = [p for p in self.powers if p.wz > self.dist - 6]
        self.blds = [b for b in self.blds if b.w1 > self.dist - 14]
        self.update_particles(dt)
        for w in self.winds:
            if w[2] - self.dist + PZ < ZC:
                w[0], w[1], w[2] = random.uniform(-9, 9), random.uniform(0.4, 7), self.dist + ZFAR * random.uniform(0.6, 1.0)

    def collide(self):
        if self.invuln > 0:
            return
        ph = 0.75 if self.roll > 0 else 1.8
        x0, x1, y0, y1 = self.px - 0.38, self.px + 0.38, self.py, self.py + ph
        z0, z1 = self.dist - 0.35, self.dist + 0.35
        for o in self.obs:
            if o.wz > z1 or o.wz + o.length < z0:
                continue
            bx0, bx1, by0, by1 = o.box
            if x1 <= bx0 or x0 >= bx1 or y1 <= by0 or y0 >= by1:
                continue
            self.hit(o, z1 - o.wz < 0.9)
            return

    def hit(self, o, front):
        if self.shield_on > 0:
            self.shield_on = 0
            self.invuln = 2.0
            self.audio.play("pop")
            self.burst(self.px, 1.0, self.dist, (110, 180, 255), 26, 5, 4, 0.7, 0.1)
            self.shake = 8
            return
        if o.kind == "train" and front:
            return self.crash(o)
        if self.stumble > 0:
            return self.crash()
        self.stumble, self.invuln = 6.0, 1.6
        self.shake = 14
        self.audio.play("hit")
        self.burst(self.px, 1.0, self.dist, (255, 120, 140), 14, 4, 3, 0.5, 0.1)
        if o.kind == "train":
            self.lane = self.prev_lane
            self.px = clamp(self.px, self.lane * LANE_W - 1.5, self.lane * LANE_W + 1.5)

    def crash(self, o=None):
        self.caught = self.stumble > 0
        if o is not None and o.kind == "train":
            self.dist = min(self.dist, o.wz - 0.4)
            self.speed = 0.0
        self.dead = True
        self.state = "crash"
        self.crash_t = 0.0
        self.shake, self.flash = 20, 0.8
        self.audio.play("hit")
        self.burst(self.px, 1.0, self.dist, (255, 110, 140), 30, 6, 5, 0.8, 0.12)
        self.vy = 6.0
        self.py = max(self.py, 0.01)

    def finish_run(self):
        self.state = "over"
        self.over_t = 0.0
        sc = int(self.score)
        self.new_record = sc > self.data["best"]
        if self.new_record:
            self.data["best"] = sc
        self.data["coins"] += self.run_coins
        self.save()
        self.audio.play("over")

    def collect(self, dt):
        ph = 0.75 if self.roll > 0 else 1.8
        mult = 2 if self.mult_t > 0 else 1
        k = min(1.0, 10 * dt)
        keep = []
        for c in self.coins:
            rel = c.wz - self.dist
            if self.magnet > 0 and 0 < rel < 16 and abs(c.x - self.px) < 6:
                c.pull = True
            if c.pull:
                c.x += (self.px - c.x) * k
                c.y += (self.py + 0.9 - c.y) * k
                c.wz += (self.dist - c.wz) * k
                rel = c.wz - self.dist
            if abs(rel) < 0.9 and abs(c.x - self.px) < 1.0 and self.py - 0.3 < c.y < self.py + ph + 0.2:
                self.run_coins += 1
                self.score += 10 * mult
                self.audio.play("coin")
                self.burst(c.x, c.y, c.wz, GOLD, 5, 2.2, 2.0, 0.35, 0.06, 4)
            else:
                keep.append(c)
        self.coins = keep
        keep = []
        for p in self.powers:
            rel = p.wz - self.dist
            if abs(rel) < 1.0 and abs(p.x - self.px) < 1.2 and self.py < 2.2:
                if p.kind == "magnet":
                    self.magnet = 9.0
                elif p.kind == "shield":
                    self.shield_on = 1.0
                else:
                    self.mult_t = 12.0
                self.audio.play("power")
                self.burst(p.x, 1.2, p.wz, (255, 255, 255), 16, 4, 3, 0.6, 0.09)
            else:
                keep.append(p)
        self.powers = keep

    # ---- отрисовка мира
    def draw_scene(self, cv, camx):
        cv.blit(self.bg, (0, 0))
        cv.blit(self.sky_far, (-130 - camx * 3, HY - 150 + 2))
        cv.blit(self.sky_near, (-130 - camx * 7, HY - 105 + 2))
        self.draw_ground(cv, camx)
        self.draw_buildings(cv, camx)
        self.draw_items(cv, camx)
        self.draw_wind(cv, camx)

    def strip(self, cv, camx, xc, wd, col, y=0.0, zs=(4.3, 8, 15, 28, 52, 95, 150)):
        xl, xr = xc - wd / 2, xc + wd / 2
        for a, b in zip(zs, zs[1:]):
            sa, sb = F / a, F / b
            ya, yb = HY + (CAMH - y) * sa, HY + (CAMH - y) * sb
            pts = [(W / 2 + (xl - camx) * sa, ya), (W / 2 + (xr - camx) * sa, ya), (W / 2 + (xr - camx) * sb, yb), (W / 2 + (xl - camx) * sb, yb)]
            pygame.draw.polygon(cv, fog(col, (a + b) / 2), pts)

    def draw_ground(self, cv, camx):
        half, dist, fill = W * 0.5, self.dist, cv.fill
        for (y, z, s, gc, swc, bc, slc) in self.rows:
            cx = half - camx * s
            fill(gc, (0, y, W, 2))
            fill(swc, (int(cx - 6.0 * s), y, int(1.3 * s) + 1, 2))
            fill(swc, (int(cx + 4.7 * s), y, int(1.3 * s) + 1, 2))
            fill(bc, (int(cx - 4.4 * s), y, int(8.8 * s) + 1, 2))
            if z < 60 and ((z + dist) % 1.7) < 0.55:
                for l in (-1, 0, 1):
                    fill(slc, (int(cx + (l * LANE_W - 1.05) * s), y, int(2.1 * s) + 1, 2))
        for sg, col in ((-1, NEON_COLS[1]), (1, NEON_COLS[0])):
            self.strip(cv, camx, sg * 4.55, 0.7, shade(col, 0.28))
            self.strip(cv, camx, sg * 4.55, 0.16, col)
        for l in (-1, 0, 1):
            for dx in (-0.8, 0.8):
                self.strip(cv, camx, l * LANE_W + dx, 0.2, (124, 120, 150))
                self.strip(cv, camx, l * LANE_W + dx, 0.07, (225, 225, 245), 0.03)

    def draw_buildings(self, cv, camx):
        d = self.dist
        lst = []
        for b in self.blds:
            cz0, cz1 = b.w0 - d + PZ, b.w1 - d + PZ
            if cz1 < ZC or cz0 > ZFAR:
                continue
            lst.append((cz0, b))
        lst.sort(key=lambda it: -it[0])
        half = W / 2
        for cz0, b in lst:
            cz1 = b.w1 - d + PZ
            z0 = max(cz0, ZC)
            z1 = min(cz1, ZFAR * 1.3)
            xi = b.x1 if b.side < 0 else b.x0     # грань, обращённая к путям
            xo = b.x0 if b.side < 0 else b.x1
            s0, s1 = F / z0, F / z1

            def pt(x, y, z):
                s = F / z
                return (half + (x - camx) * s, HY + (CAMH - y) * s)
            zm = (z0 + z1) / 2
            side_poly = [pt(xi, 0, z0), pt(xi, 0, z1), pt(xi, b.h, z1), pt(xi, b.h, z0)]
            pygame.draw.polygon(cv, fog(shade(b.col, 0.78), zm), side_poly)
            if cz0 >= ZC:
                fr = [pt(b.x0, 0, z0), pt(b.x1, 0, z0), pt(b.x1, b.h, z0), pt(b.x0, b.h, z0)]
                pygame.draw.polygon(cv, fog(shade(b.col, 1.0), z0), fr)
                pygame.draw.polygon(cv, fog(shade(b.col, 1.3), z0), [fr[3], fr[2], (fr[2][0], fr[2][1] + 3 * s0), (fr[3][0], fr[3][1] + 3 * s0)])
            if z0 < 75:
                # окна на боковой грани
                for c, r, ci in b.lit_s:
                    za, zb = b.w0 - d + PZ + 0.7 + c * 2.4, b.w0 - d + PZ + 0.7 + c * 2.4 + 1.4
                    if zb < ZC:
                        continue
                    za = max(za, ZC)
                    ya, yb = 1.2 + r * 3.0, 1.2 + r * 3.0 + 1.6
                    pygame.draw.polygon(cv, fog(WIN_COLS[ci], za), [pt(xi, ya, za), pt(xi, ya, zb), pt(xi, yb, zb), pt(xi, yb, za)])
                if cz0 >= ZC:
                    xl = b.x0
                    for c, r, ci in b.lit_f:
                        xa, xb = xl + 0.7 + c * 2.4, xl + 0.7 + c * 2.4 + 1.4
                        ya, yb = 1.2 + r * 3.0, 1.2 + r * 3.0 + 1.6
                        p0, p1 = pt(xa, yb, z0), pt(xb, ya, z0)
                        cv.fill(fog(WIN_COLS[ci], z0), (int(p0[0]), int(p0[1]), max(1, int(p1[0] - p0[0])), max(1, int(p1[1] - p0[1]))))
            if b.sign:
                ci, u = b.sign
                col = NEON_COLS[ci]
                ya, yb = b.h * u, b.h * u + 0.7
                pygame.draw.polygon(cv, fog(col, z0), [pt(xi, ya, z0), pt(xi, ya, z1), pt(xi, yb, z1), pt(xi, yb, z0)])
                if z0 < 60:
                    gp = pt(xi, ya + 0.35, min(z1, z0 + 6))
                    self.glow(cv, gp[0], gp[1], 1.8 * F / min(z1, z0 + 6), shade(col, 0.55))

    def draw_box(self, cv, camx, x0, x1, y0, y1, cz0, cz1, col):
        """Параллелепипед. Возвращает прямоугольник передней грани (или None)."""
        if cz1 < ZC:
            return None
        z0, z1 = max(cz0, ZC), min(cz1, ZFAR * 1.4)
        half = W / 2

        def pt(x, y, z):
            s = F / z
            return (half + (x - camx) * s, HY + (CAMH - y) * s)
        zm = (z0 + z1) / 2
        xs = x0 if camx < x0 else (x1 if camx > x1 else None)
        if xs is not None:
            pygame.draw.polygon(cv, fog(shade(col, 0.68), zm), [pt(xs, y0, z0), pt(xs, y0, z1), pt(xs, y1, z1), pt(xs, y1, z0)])
        if y1 < CAMH:
            pygame.draw.polygon(cv, fog(shade(col, 1.18), zm), [pt(x0, y1, z0), pt(x1, y1, z0), pt(x1, y1, z1), pt(x0, y1, z1)])
        if cz0 >= ZC:
            a, b = pt(x0, y1, z0), pt(x1, y0, z0)
            r = pygame.Rect(int(a[0]), int(a[1]), max(1, int(b[0] - a[0])), max(1, int(b[1] - a[1])))
            cv.fill(fog(col, z0), r)
            return r
        return None

    def draw_train(self, cv, camx, o, cz0, cz1):
        x0, x1, _, y1 = o.box
        body, acc = o.col, o.accent
        half = W / 2
        z0, z1 = max(cz0, ZC), min(cz1, ZFAR * 1.4)

        def pt(x, y, z):
            s = F / z
            return (half + (x - camx) * s, HY + (CAMH - y) * s)
        zm = (z0 + z1) / 2
        xs = x0 if camx < x0 else (x1 if camx > x1 else None)
        if xs is not None:
            pygame.draw.polygon(cv, fog(shade(body, 0.68), zm), [pt(xs, 0.0, z0), pt(xs, 0.0, z1), pt(xs, y1, z1), pt(xs, y1, z0)])
            pygame.draw.polygon(cv, fog(shade(body, 0.3), zm), [pt(xs, 0.0, z0), pt(xs, 0.0, z1), pt(xs, 0.5, z1), pt(xs, 0.5, z0)])
            pygame.draw.polygon(cv, fog(acc, zm), [pt(xs, 0.95, z0), pt(xs, 0.95, z1), pt(xs, 1.3, z1), pt(xs, 1.3, z0)])
            if z0 < 85:
                zz = cz0 + 1.3
                while zz < cz1 - 2.2:
                    za, zb = max(zz, ZC), zz + 1.6
                    if zb > ZC:
                        pygame.draw.polygon(cv, fog((34, 38, 78), za), [pt(xs, 1.75, za), pt(xs, 1.75, zb), pt(xs, 2.7, zb), pt(xs, 2.7, za)])
                        pygame.draw.polygon(cv, fog((90, 150, 210), za), [pt(xs, 2.3, za), pt(xs, 2.3, zb), pt(xs, 2.7, zb), pt(xs, 2.7, za)])
                    zz += 2.5
        pygame.draw.polygon(cv, fog(shade(body, 1.15), zm), [pt(x0, y1, z0), pt(x1, y1, z0), pt(x1, y1, z1), pt(x0, y1, z1)])
        if z0 < 90:
            pygame.draw.polygon(cv, fog(shade(body, 0.92), zm), [pt(-0.35 + (x0 + x1) / 2, y1, z0), pt(0.35 + (x0 + x1) / 2, y1, z0), pt(0.35 + (x0 + x1) / 2, y1, z1), pt(-0.35 + (x0 + x1) / 2, y1, z1)])
        if cz0 >= ZC:
            s = F / z0
            def R(xa, xb, ya, yb):
                a, b = pt(xa, yb, z0), pt(xb, ya, z0)
                return pygame.Rect(int(a[0]), int(a[1]), max(1, int(b[0] - a[0])), max(1, int(b[1] - a[1])))
            cv.fill(fog(body, z0), R(x0, x1, 0.0, y1))
            cv.fill(fog(shade(body, 0.3), z0), R(x0, x1, 0.0, 0.5))
            cv.fill(fog(acc, z0), R(x0, x1, 0.95, 1.3))
            cv.fill(fog((24, 26, 56), z0), R(x0 + 0.25, x1 - 0.25, 1.65, 2.75))
            cv.fill(fog((84, 140, 204), z0), R(x0 + 0.25, x1 - 0.25, 2.35, 2.75))
            cv.fill(fog((255, 150, 30), z0), R(x0 + 0.5, x1 - 0.5, 2.9, 3.1))
            cx = (x0 + x1) / 2
            cv.fill(fog(shade(body, 0.7), z0), R(cx - 0.04, cx + 0.04, 1.65, 2.75))
            for sg in (-1, 1):
                hp = pt(cx + sg * 0.7, 0.75, z0)
                pygame.draw.circle(cv, fog((255, 250, 210), z0), hp, max(2, int(0.2 * s)))
                if z0 < 70:
                    self.glow(cv, hp[0], hp[1], 1.1 * s, (140, 130, 80))
        if z0 < 60 and y1 > 0:
            pass

    def draw_obstacle(self, cv, camx, o):
        cz0 = o.wz - self.dist + PZ
        cz1 = cz0 + o.length
        x0, x1, y0, y1 = o.box
        if o.kind == "train":
            return self.draw_train(cv, camx, o, cz0, cz1)
        if o.kind == "barrier":
            for xa, xb in ((x0, x0 + 0.2), (x1 - 0.2, x1)):
                self.draw_box(cv, camx, xa, xb, 0.0, 0.55, cz0 + 0.2, cz1 - 0.2, (70, 66, 96))
            r = self.draw_box(cv, camx, x0, x1, 0.55, y1, cz0, cz1, (236, 236, 244))
            if r and r.w > 6:
                n = 8
                cw = r.w / n
                for i in range(0, n, 2):
                    pygame.draw.rect(cv, fog((226, 50, 70), cz0), (r.x + i * cw, r.y, math.ceil(cw), r.h))
            lx = self.draw_pt((x0 + x1) / 2, 1.3, cz0, camx)
            self.glow(cv, lx[0], lx[1], 0.5 * F / max(cz0, ZC) * (0.6 + 0.4 * math.sin(self.t * 8)), (255, 60, 70))
            return
        for xa, xb in ((x0, x0 + 0.2), (x1 - 0.2, x1)):
            self.draw_box(cv, camx, xa, xb, 0.0, y1, cz0 + 0.1, cz1 - 0.1, (70, 66, 96))
        r = self.draw_box(cv, camx, x0, x1, y0, y1, cz0, cz1, (250, 206, 40))
        if r and r.w > 6:
            n = 10
            cw = r.w / n
            for i in range(0, n, 2):
                pygame.draw.rect(cv, fog((30, 28, 50), cz0), (r.x + i * cw, r.y, math.ceil(cw), r.h))
        lx = self.draw_pt((x0 + x1) / 2, y0 - 0.1, cz0, camx)
        self.glow(cv, lx[0], lx[1], 0.5 * F / max(cz0, ZC), (255, 190, 40))

    @staticmethod
    def draw_pt(x, y, z, camx):
        z = max(z, ZC)
        s = F / z
        return (W / 2 + (x - camx) * s, HY + (CAMH - y) * s)

    def draw_lamp(self, cv, camx, k):
        cz = k * LAMP_SP - self.dist + PZ
        s = F / cz
        for sg in (-1, 1):
            x = sg * 5.7
            bx, by = W / 2 + (x - camx) * s, HY + CAMH * s
            hx, hy = W / 2 + (x - sg * 0.9 - camx) * s, HY + (CAMH - 5.4) * s
            tx, ty = bx, HY + (CAMH - 5.2) * s
            col = fog((34, 26, 66), cz)
            pygame.draw.line(cv, col, (bx, by), (tx, ty), max(1, int(0.16 * s)))
            pygame.draw.line(cv, col, (tx, ty), (hx, hy), max(1, int(0.1 * s)))
            lc = fog((255, 226, 160), cz)
            pygame.draw.circle(cv, lc, (hx, hy + 0.05 * s), max(1, int(0.14 * s)))
            if cz < 110:
                self.glow(cv, hx, hy, 1.4 * s, (110, 84, 44))

    def draw_gantry(self, cv, camx, k):
        cz = k * GANTRY_SP - self.dist + PZ
        s = F / cz
        col = fog((50, 40, 90), cz)
        top = HY + (CAMH - 6.4) * s
        for sg in (-1, 1):
            x = W / 2 + (sg * 5.15 - camx) * s
            pygame.draw.line(cv, col, (x, HY + CAMH * s), (x, top), max(1, int(0.3 * s)))
        pygame.draw.line(cv, col, (W / 2 + (-5.3 - camx) * s, top), (W / 2 + (5.3 - camx) * s, top), max(2, int(0.42 * s)))
        for l, lc in zip((-1, 0, 1), ((70, 255, 140), (255, 70, 90), (70, 255, 140))):
            x = W / 2 + (l * LANE_W - camx) * s
            pygame.draw.circle(cv, fog(lc, cz), (x, top + 0.45 * s), max(1, int(0.17 * s)))
            if cz < 100:
                self.glow(cv, x, top + 0.45 * s, 1.1 * s, shade(lc, 0.45))

    def draw_coin(self, cv, camx, c):
        cz = c.wz - self.dist + PZ
        sx, sy = self.draw_pt(c.x, c.y, cz, camx)
        s = F / cz
        r = 0.34 * s
        w = max(2, r * abs(math.cos(self.t * 5 + c.ph)))
        rect = pygame.Rect(sx - w, sy - r, 2 * w, 2 * r)
        pygame.draw.ellipse(cv, fog((180, 110, 10), cz), rect)
        pygame.draw.ellipse(cv, fog(GOLD, cz), rect.inflate(-max(2, w * 0.35), -max(2, r * 0.3)))
        if w > 5:
            pygame.draw.ellipse(cv, fog((255, 246, 170), cz), rect.inflate(-w * 1.1, -r * 1.0))
        if cz < 60:
            self.glow(cv, sx, sy, 1.4 * r, (70, 52, 6))

    def draw_power(self, cv, camx, p):
        cz = p.wz - self.dist + PZ
        y = 1.3 + math.sin(self.t * 3 + p.wz) * 0.15
        sx, sy = self.draw_pt(p.x, y, cz, camx)
        s = F / cz
        self.glow(cv, sx, sy, 1.8 * s, (110, 100, 130))
        draw_badge(cv, p.kind, int(sx), int(sy), max(4, int(0.55 * s)), self.t)

    def draw_particle(self, cv, camx, p):
        cz = p[2] - self.dist + PZ
        if cz < ZC or cz > 90:
            return
        sx, sy = self.draw_pt(p[0], p[1], cz, camx)
        f = clamp(p[6] / p[7], 0, 1)
        r = max(1, int(p[9] * F / cz * (0.4 + 0.6 * f)))
        pygame.draw.circle(cv, fog(mix((20, 10, 40), p[8], f ** 0.5), cz), (sx, sy), r)

    def draw_player(self, cv, camx):
        s = F / PZ
        px = self.px if not self.dead else self.px
        sx, sy = W / 2 + (px - camx) * s, HY + (CAMH - self.py) * s
        gy = HY + CAMH * s
        air = clamp(self.py / 2.4, 0, 1)
        sw = int(1.5 * s * (1 - 0.4 * air))
        sh = pygame.transform.smoothscale(self.shadow_img, (max(4, sw), max(2, int(sw * 0.31))))
        cv.blit(sh, (sx - sh.get_width() // 2, gy - sh.get_height() // 2))
        if self.invuln > 0 and int(self.t * 16) % 2 == 0 and not self.dead:
            return
        pal = self.pal()
        if self.dead:
            mode, ang = "crash", self.crash_t * 9
        elif self.roll > 0:
            mode, ang = "roll", (1 - self.roll / 0.65) * math.pi * 3
        elif self.py > 0.05:
            mode, ang = "jump", 0
        else:
            mode, ang = "run", 0
        lean = self.lean if mode != "crash" else 0
        draw_runner(cv, sx, sy, s, pal, self.anim_t, mode, lean, ang, dizzy=self.dead and self.crash_t > 0.5)
        if self.shield_on > 0:
            cy = sy - 0.95 * s
            r = int(1.2 * s)
            self.glow(cv, sx, cy, r * 1.5, (30, 70, 150))
            pygame.draw.circle(cv, (110, 180, 255), (sx, cy), r, 3)
            pygame.draw.arc(cv, (230, 245, 255), (sx - r + 6, cy - r + 6, 2 * r - 12, 2 * r - 12), 1.9, 2.8, 4)
        if self.magnet > 0:
            for i in range(5):
                a = self.t * 4 + i * 1.256
                pygame.draw.circle(cv, (255, 90, 110), (sx + math.cos(a) * 0.9 * s, sy - 0.95 * s + math.sin(a) * 1.1 * s), max(2, int(0.05 * s)))

    def draw_guard(self, cv, camx):
        g = clamp(self.guard_t, 0, 1)
        cz = lerp(3.0, 4.35, g * g * (3 - 2 * g))
        s = F / cz
        sx, sy = W / 2 + (self.px * 0.95 - camx) * s, HY + CAMH * s
        draw_runner(cv, sx, sy, s, GUARD, self.anim_t * 1.05 + 0.4, "run", self.lean)

    def pal(self):
        o = OUTFITS[self.preview if self.state == "menu" else self.data["outfit"]]
        return dict(skin=(246, 196, 150), hair=(40, 28, 36), top=o["top"], accent=o["accent"], pants=o["pants"], shoe=(244, 244, 250), scarf=True, pack=True)

    def draw_items(self, cv, camx):
        d = self.dist
        items = []
        kmin, kmax = math.ceil((d - PZ + ZC) / LAMP_SP), math.floor((d - PZ + ZFAR) / LAMP_SP)
        for k in range(kmin, kmax + 1):
            items.append((k * LAMP_SP - d + PZ, 0, k))
        kmin, kmax = math.ceil((d - PZ + ZC) / GANTRY_SP), math.floor((d - PZ + ZFAR) / GANTRY_SP)
        for k in range(kmin, kmax + 1):
            items.append((k * GANTRY_SP - d + PZ + 0.01, 1, k))
        for o in self.obs:
            cz0 = o.wz - d + PZ
            if cz0 + o.length < ZC or cz0 > ZFAR:
                continue
            items.append((max(cz0, ZC), 2, o))
        for c in self.coins:
            cz = c.wz - d + PZ
            if ZC < cz < ZFAR * 0.8:
                items.append((cz, 3, c))
        for p in self.powers:
            cz = p.wz - d + PZ
            if ZC < cz < ZFAR:
                items.append((cz, 4, p))
        for p in self.parts:
            cz = p[2] - d + PZ
            if ZC < cz < 90:
                items.append((cz, 5, p))
        items.append((PZ, 6, None))
        if self.guard_t > 0.02:
            items.append((4.35, 7, None))
        items.sort(key=lambda it: -it[0])
        for _, kind, obj in items:
            if kind == 0:
                self.draw_lamp(cv, camx, obj)
            elif kind == 1:
                self.draw_gantry(cv, camx, obj)
            elif kind == 2:
                self.draw_obstacle(cv, camx, obj)
            elif kind == 3:
                self.draw_coin(cv, camx, obj)
            elif kind == 4:
                self.draw_power(cv, camx, obj)
            elif kind == 5:
                self.draw_particle(cv, camx, obj)
            elif kind == 6:
                self.draw_player(cv, camx)
            else:
                self.draw_guard(cv, camx)

    def draw_wind(self, cv, camx):
        if self.speed < 20 or self.state == "menu":
            return
        k = clamp((self.speed - 20) / 12, 0, 1)
        for x, y, wz in self.winds:
            cz = wz - self.dist + PZ
            if cz < 2.5 or cz > 100:
                continue
            a, b = self.draw_pt(x, y, cz, camx), self.draw_pt(x, y, cz + 3.5 * k, camx)
            pygame.draw.line(cv, fog((255, 240, 255), cz), a, b, 1)

    # ---- интерфейс
    def draw_ui(self, cv):
        st = self.state
        if st == "menu":
            self.ui_menu(cv)
        elif st in ("play", "countdown", "crash"):
            self.ui_hud(cv)
            if st == "countdown":
                self.ui_countdown(cv)
        elif st == "pause":
            self.ui_hud(cv)
            self.ui_pause(cv)
        elif st == "over":
            self.ui_over(cv)
        if self.flash > 0:
            fl = pygame.Surface((W, H), pygame.SRCALPHA)
            fl.fill((255, 40, 80, int(150 * self.flash)))
            cv.blit(fl, (0, 0))

    def panel(self, cv, rect, alpha=170, col=(16, 8, 44)):
        s = pygame.Surface(rect.size, pygame.SRCALPHA)
        pygame.draw.rect(s, col + (alpha,), s.get_rect(), border_radius=26)
        pygame.draw.rect(s, (255, 255, 255, 40), s.get_rect(), 2, border_radius=26)
        cv.blit(s, rect.topleft)

    def ui_menu(self, cv):
        cx = 250
        self.panel(cv, pygame.Rect(40, 40, 420, 150), 120)
        for off, col in (((5, 5), NEON_COLS[0]), ((-3, -3), NEON_COLS[1])):
            self.txt(cv, "NEON", 84, (cx + off[0], 92 + off[1]), col, shadow=False)
            self.txt(cv, "DASH", 84, (cx + off[0], 160 + off[1]), col, shadow=False)
        self.txt(cv, "NEON", 84, (cx, 92), (255, 255, 255), shadow=False)
        self.txt(cv, "DASH", 84, (cx, 160), (255, 255, 255), shadow=False)
        self.panel(cv, pygame.Rect(40, 260, 420, 390), 130)
        self.btns["play"].draw(self, cv, pulse=0.02 * math.sin(self.t * 3))
        o = OUTFITS[self.preview]
        owned = self.preview in self.data["owned"]
        self.btns["prev"].draw(self, cv)
        self.btns["next"].draw(self, cv)
        self.txt(cv, "НАРЯД", 18, (250, 452), (190, 170, 240), bold=False)
        self.txt(cv, o["name"], 34, (250, 505))
        sw = pygame.Rect(0, 0, 54, 14)
        sw.center = (250, 540)
        pygame.draw.rect(cv, o["top"], (sw.x, sw.y, 27, 14), border_radius=7)
        pygame.draw.rect(cv, o["accent"], (sw.x + 27, sw.y, 27, 14), border_radius=7)
        if owned:
            self.txt(cv, "ВЫБРАНО" if self.preview == self.data["outfit"] else "ДОСТУПНО", 20, (250, 604), (120, 255, 190))
        else:
            can = self.data["coins"] >= o["cost"]
            self.btns["buy"].col = (255, 170, 30) if can else (110, 100, 140)
            self.btns["buy"].draw(self, cv, label=f"КУПИТЬ  {o['cost']}")
        # шапка справа
        self.panel(cv, pygame.Rect(W - 330, 24, 250, 98), 130)
        self.txt(cv, "РЕКОРД", 18, (W - 205, 48), (190, 170, 240), bold=False)
        self.txt(cv, f"{self.data['best']:,}".replace(",", " "), 36, (W - 205, 82))
        self.panel(cv, pygame.Rect(W - 330, 132, 250, 62), 130)
        pygame.draw.circle(cv, (150, 90, 10), (W - 296, 163), 16)
        pygame.draw.circle(cv, GOLD, (W - 296, 163), 14)
        pygame.draw.circle(cv, (255, 244, 170), (W - 296, 163), 7)
        self.txt(cv, str(self.data["coins"]), 32, (W - 268, 163), anchor="l")
        self.btns["mute"].draw(self, cv)
        self.txt(cv, "← →  линии    ↑  прыжок    ↓  кувырок    •    свайпы мышью", 20, (W // 2 + 120, H - 28), (255, 230, 245), bold=False)

    def ui_hud(self, cv):
        sc = int(self.score)
        self.txt(cv, f"{sc:,}".replace(",", " "), 62, (32, 22), anchor="tl")
        self.txt(cv, f"рекорд {self.data['best']:,}".replace(",", " "), 20, (36, 90), (255, 220, 240), anchor="tl", bold=False)
        # монеты
        pygame.draw.circle(cv, (150, 90, 10), (W - 250, 50), 19)
        pygame.draw.circle(cv, GOLD, (W - 250, 50), 17)
        pygame.draw.circle(cv, (255, 244, 170), (W - 250, 50), 8)
        self.txt(cv, str(self.run_coins), 40, (W - 224, 50), anchor="l")
        if self.state in ("play", "countdown"):
            self.btns["pause"].draw(self, cv)
        # бонусы
        items = []
        if self.magnet > 0:
            items.append(("magnet", self.magnet / 9.0))
        if self.shield_on > 0:
            items.append(("shield", 1.0))
        if self.mult_t > 0:
            items.append(("x2", self.mult_t / 12.0))
        for i, (k, f) in enumerate(items):
            x, y = 62 + i * 86, 150
            draw_badge(cv, k, x, y, 26)
            pygame.draw.arc(cv, (255, 255, 255), (x - 33, y - 33, 66, 66), math.pi / 2, math.pi / 2 + 2 * math.pi * f, 5)
        if self.stumble > 0 and self.state == "play":
            self.txt(cv, "ОСТОРОЖНО! Охранник рядом", 26, (W // 2, 120), (255, 120, 140))
        if self.state == "play" and self.hint_t > 0 and self.data["best"] < 200:
            self.txt(cv, "← →  линии    ↑  прыжок    ↓  кувырок", 28, (W // 2, H - 60), (255, 255, 255))

    def ui_countdown(self, cv):
        n = math.ceil(self.cd)
        frac = self.cd - math.floor(self.cd) if self.cd > 0 else 0
        size = int(120 + 60 * frac)
        label = str(n) if n >= 1 else "GO!"
        self.txt(cv, label, size, (W // 2, 300), (255, 240, 120))

    def ui_pause(self, cv):
        cv.blit(self.dim, (0, 0))
        self.panel(cv, pygame.Rect(W // 2 - 260, 150, 520, 380), 200)
        self.txt(cv, "ПАУЗА", 64, (W // 2, 225))
        self.btns["resume"].draw(self, cv)
        self.btns["pmenu"].draw(self, cv)
        self.btns["mute"].draw(self, cv)

    def ui_over(self, cv):
        cv.blit(self.dim, (0, 0))
        e = clamp(self.over_t / 0.45, 0, 1)
        e = 1 - (1 - e) ** 3
        cy = int(lerp(H + 120, 350, e))
        r = pygame.Rect(0, 0, 640, 540)
        r.center = (W // 2, cy)
        self.panel(cv, r, 215)
        oy = cy - 330
        for k in ('again', 'omenu'):
            self.btns[k].rect.centery = cy + 215
        self.txt(cv, "ПОЙМАН!" if self.caught else "АВАРИЯ!", 62, (W // 2, 112 + oy), (255, 110, 150))
        self.txt(cv, "ОЧКИ", 20, (W // 2, 170 + oy), (190, 170, 240), bold=False)
        shown = int(self.score * clamp(self.over_t / 0.9, 0, 1))
        self.txt(cv, f"{shown:,}".replace(",", " "), 86, (W // 2, 232 + oy), (255, 240, 130))
        if self.new_record and int(self.t * 3) % 2 == 0:
            self.txt(cv, "НОВЫЙ РЕКОРД!", 30, (W // 2, 296 + oy), (120, 255, 190))
        elif not self.new_record:
            self.txt(cv, f"рекорд {self.data['best']:,}".replace(",", " "), 26, (W // 2, 296 + oy), (200, 185, 245), bold=False)
        pygame.draw.circle(cv, (150, 90, 10), (W // 2 - 90, 372 + oy), 20)
        pygame.draw.circle(cv, GOLD, (W // 2 - 90, 372 + oy), 18)
        pygame.draw.circle(cv, (255, 244, 170), (W // 2 - 90, 372 + oy), 9)
        self.txt(cv, f"+{self.run_coins}", 44, (W // 2 - 60, 372 + oy), anchor="l")
        self.txt(cv, f"дистанция  {int(self.dist)} м", 26, (W // 2, 432 + oy), (200, 185, 245), bold=False)
        self.btns["again"].draw(self, cv)
        self.btns["omenu"].draw(self, cv)

    # ---- кадр
    def render(self):
        cv = self.canvas
        camx = self.cam
        self.draw_scene(cv, camx)
        cv.blit(self.vignette, (0, 0))
        self.draw_ui(cv)
        if self.fade > 0:
            self.fade_s.set_alpha(int(255 * clamp(self.fade, 0, 1)))
            cv.blit(self.fade_s, (0, 0))
        ox = oy = 0
        if self.shake > 0.3:
            ox, oy = random.uniform(-1, 1) * self.shake, random.uniform(-1, 1) * self.shake
            self.screen.fill((12, 4, 30))
        self.screen.blit(cv, (ox, oy))

    def run(self):
        while True:
            dt = min(self.clock.tick(60) / 1000.0, 0.05)
            for e in pygame.event.get():
                self.handle(e)
            self.update(dt)
            self.render()
            pygame.display.flip()


def make_icon(surf, n):
    surf.fill((0, 0, 0, 0))
    pygame.draw.rect(surf, (22, 10, 56), (0, 0, n, n), border_radius=n // 5)
    for i in range(n // 2):
        t = i / (n / 2)
        pygame.draw.line(surf, mix((255, 64, 170), (0, 226, 255), t), (0, int(n * 0.55) + i), (n, int(n * 0.55) + i))
    mask = pygame.Surface((n, n), pygame.SRCALPHA)
    pygame.draw.rect(mask, (255, 255, 255, 255), (0, 0, n, n), border_radius=n // 5)
    sun = pygame.Surface((n, n), pygame.SRCALPHA)
    pygame.draw.circle(sun, (255, 190, 90, 255), (n // 2, int(n * 0.52)), int(n * 0.3))
    pygame.draw.rect(sun, (0, 0, 0, 0), (0, int(n * 0.52), n, int(n * 0.5)))
    surf.blit(sun, (0, 0))
    f = pygame.font.Font(None, int(n * 0.78))
    img = f.render("N", True, (255, 255, 255))
    surf.blit(f.render("N", True, (255, 64, 170)), img.get_rect(center=(n // 2 + n // 40, n // 2 + n // 40)))
    surf.blit(f.render("N", True, (0, 226, 255)), img.get_rect(center=(n // 2 - n // 60, n // 2 - n // 60)))
    surf.blit(img, img.get_rect(center=(n // 2, n // 2)))
    surf.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)


if __name__ == "__main__":
    Game().run()
