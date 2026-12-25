"""ASCII eye: follows the mouse cursor, blinks when you click.

    py ascii_eye.py            run it
    py ascii_eye.py --cell 4   smaller characters (more detail, slower)

Left click: blink    M or right click: options    F: fullscreen    Esc: quit
Your options are remembered in settings.json next to this file.
"""
import argparse
import colorsys
import ctypes
import json
import math
import os
import random
import sys
import warnings

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
warnings.filterwarnings("ignore", message="pkg_resources is deprecated")

import numpy as np
import pygame

CHARSETS = {
    "Mixed": " .:-=+*<>/|01742358#%@",
    "Binary": " .:01",
    "Symbols": " .,:;~+*<>/|=#%&@$",
    "Letters": " .:ivcxoahkbdpqwmZUXBMW",
    "Blocks": " .\u2591\u2592\u2593\u2588",
}
SETTINGS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.json")
IRIS_R = 0.60           # sizes are in half-window-widths
PUPIL_R = 0.265
GAZE_X, GAZE_Y = 0.27, 0.13

# Eyelid outlines: x in half-widths, y in half-heights (down is positive)
LID_X = [-0.96, -0.70, -0.40, 0.00, 0.40, 0.75, 1.03]
LID_TOP = [-0.13, -0.42, -0.60, -0.63, -0.52, -0.27, 0.13]
LID_BOTTOM = [-0.11, 0.16, 0.39, 0.57, 0.63, 0.50, 0.15]


# Each palette: iris from the pupil outwards, iris streaks, veins, bright skin, dark skin
PALETTES = {
    "Red": ([(150, 40, 30), (232, 120, 92), (226, 62, 52), (205, 30, 34), (140, 14, 24)],
            (80, 4, 12), (150, 22, 28), (245, 62, 62), (185, 30, 42)),
    "Blue": ([(35, 95, 160), (92, 190, 222), (66, 148, 226), (46, 104, 212), (28, 60, 150)],
             (10, 18, 95), (40, 55, 130), (88, 178, 250), (42, 88, 200)),
}


def add_palette(name, hue, inner, sat=1.0):
    """Build a palette from a main hue and the hue next to the pupil (both 0-1)."""
    def c(h, s, v):
        return tuple(int(255 * k) for k in colorsys.hsv_to_rgb(h % 1, s * sat, v))
    mid = (hue + inner) / 2
    PALETTES[name] = ([c(inner, .78, .62), c(inner, .58, .90), c(mid, .70, .88), c(hue, .80, .82), c(hue, .84, .56)],
                      c(hue, .92, .33), c(hue, .75, .50), c(mid, .66, .97), c(hue, .80, .76))


add_palette("Green", 0.38, 0.27)
add_palette("Purple", 0.76, 0.86)
add_palette("Pink", 0.92, 0.98)
add_palette("Gold", 0.09, 0.14)
add_palette("Cyan", 0.51, 0.46)
add_palette("White", 0.60, 0.58, 0.10)

# Sliders: key, label, lowest, highest, default, how the value is shown
SLIDERS = [
    ("pupil", "Pupil size", 0.4, 1.6, 1.0, "{:.0%}"),
    ("iris_size", "Iris size", 0.8, 1.25, 1.0, "{:.0%}"),
    ("brightness", "Brightness", 0.5, 1.8, 1.0, "{:.0%}"),
    ("skin_amount", "Skin patches", 0.0, 1.0, 0.5, "{:.0%}"),
    ("follow", "Follow speed", 3.0, 30.0, 15.0, "{:.0f}"),
    ("range", "Look range", 0.0, 1.3, 1.0, "{:.0%}"),
    ("blink_speed", "Blink speed", 0.2, 2.0, 1.0, "{:.0%}"),
    ("auto_blink", "Auto blink every", 0.0, 15.0, 6.0, "{:.0f} s"),
    ("glitch", "Glitches", 0.0, 3.0, 1.0, "{:.0%}"),
    ("cell", "Character size", 3, 14, 5, "{:.0f} px"),
]
CHOICES = [
    ("iris_colour", "Eye colour", list(PALETTES), "Red"),
    ("skin_colour", "Skin colour", list(PALETTES), "Red"),
    ("chars", "Characters", list(CHARSETS), "Mixed"),
    ("idle", "Look around when idle", ["On", "Off"], "On"),
]


def default_settings():
    return {**{s[0]: s[4] for s in SLIDERS}, **{c[0]: c[3] for c in CHOICES}}


# Randomize stays inside these limits so the result always looks good and runs smoothly
RANDOM_LIMITS = {"brightness": (0.8, 1.4), "skin_amount": (0.15, 0.85), "follow": (6, 30), "range": (0.6, 1.3),
                 "blink_speed": (0.5, 1.6), "auto_blink": (2, 12), "glitch": (0, 2.5), "cell": (5, 9)}


def random_settings():
    settings = {}
    for key, _, lo, hi, default, _ in SLIDERS:
        lo, hi = RANDOM_LIMITS.get(key, (lo, hi))
        settings[key] = random.randint(lo, hi) if isinstance(default, int) else random.uniform(lo, hi)
    for key, _, options, _ in CHOICES:
        settings[key] = random.choice(options)
    settings["idle"] = "On"
    return settings


def load_settings():
    settings = default_settings()
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            saved = json.load(f)
        for key, _, lo, hi, _, _ in SLIDERS:
            if isinstance(saved.get(key), (int, float)):
                settings[key] = min(hi, max(lo, saved[key]))
        for key, _, options, _ in CHOICES:
            if saved.get(key) in options:
                settings[key] = saved[key]
    except (OSError, ValueError, AttributeError, TypeError):
        pass                                    # missing or damaged file: use defaults
    settings["cell"] = int(settings["cell"])
    return settings


def save_settings(settings):
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=2)
    except OSError as error:
        print("Could not save settings:", error)


def smoothstep(lo, hi, v):
    t = np.clip((v - lo) / (hi - lo), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def value_noise(rng, h, w, ny, nx):
    """Smooth random field of shape (h, w) with about ny * nx blobs."""
    ny, nx = max(1, int(ny)), max(1, int(nx))
    grid = rng.random((ny + 2, nx + 2))
    y, x = np.linspace(0, ny, h), np.linspace(0, nx, w)
    yi, xi = y.astype(int), x.astype(int)
    fy, fx = smoothstep(0, 1, y - yi)[:, None], smoothstep(0, 1, x - xi)[None]
    a = grid[yi][:, xi] * (1 - fx) + grid[yi][:, xi + 1] * fx
    b = grid[yi + 1][:, xi] * (1 - fx) + grid[yi + 1][:, xi + 1] * fx
    return a * (1 - fy) + b * fy


def ring_noise(rng, n, count):
    """Smooth random values around a circle (no seam)."""
    keys = rng.random(count)
    return np.interp(np.arange(n) / n * count, np.arange(count + 1), np.append(keys, keys[0]))


def iris_pattern(rng, n_ang=1440, n_rad=64):
    """Light and streaks of the iris by (angle, distance from pupil edge to iris edge)."""
    r = np.linspace(0, 1, n_rad)[None]
    ang = np.arange(n_ang)[:, None] / n_ang * math.tau
    fibres = sum(w * ring_noise(rng, n_ang, c) for c, w in ((34, 0.35), (90, 0.4), (210, 0.25)))
    light = 0.55 + 0.95 * fibres[:, None]

    streaks = np.zeros((n_ang, n_rad))
    for _ in range(44):
        centre = rng.random() * math.tau + rng.normal(0, 0.10) * r
        width = rng.uniform(0.026, 0.065) * (1.25 - 0.7 * r)
        start, length = rng.choice([0.0, 0.0, 0.3, 0.5]), rng.uniform(0.3, 0.75)
        gap = (ang - centre + math.pi) % math.tau - math.pi
        along = smoothstep(start - 0.05, start + 0.05, r) * (1 - smoothstep(start + length * 0.6, start + length, r))
        streaks = np.maximum(streaks, np.exp(-(gap / width) ** 2) * along * rng.uniform(0.7, 1))

    return light, streaks


def paint_iris(pattern, ramp, dark):
    light, streaks = pattern
    r = np.linspace(0, 1, streaks.shape[1])
    colour = np.stack([np.interp(r, [0.0, 0.12, 0.45, 0.8, 1.0], np.array(ramp)[:, k]) for k in range(3)], -1)
    tex = colour[None] * light[..., None]
    tex += (np.array(dark) - tex) * (streaks * 0.92)[..., None]
    return tex.astype(np.float32)


class Eye:
    """The picture: turns gaze / pupil / blink values into characters and colours."""

    def __init__(self, width, height, cell, settings=None):
        self.cw, self.ch = cell, max(cell + 1, round(cell * 1.6))
        self.cols, self.rows = max(40, width // self.cw), max(20, height // self.ch)
        self.size = (self.cols * self.cw, self.rows * self.ch)
        self.rng = rng = np.random.default_rng(11)
        rows, cols = self.rows, self.cols

        self.x = np.linspace(-1, 1, cols, dtype=np.float32)[None]
        self.half_h = self.size[1] / self.size[0]
        self.yn = np.linspace(-1, 1, rows, dtype=np.float32)[:, None]
        self.y = self.yn * self.half_h
        self.top = np.polyval(np.polyfit(LID_X, LID_TOP, 4), self.x).astype(np.float32)
        self.bottom = np.polyval(np.polyfit(LID_X, LID_BOTTOM, 4), self.x).astype(np.float32)
        self.meet = self.top + 0.68 * (self.bottom - self.top)

        self.pattern = iris_pattern(rng)
        n_ang = len(self.pattern[0])
        ang = np.arange(n_ang) / n_ang * math.tau
        self.pupil_shape = 1 + 0.025 * np.sin(3 * ang + 1) + 0.02 * np.sin(5 * ang) + 0.012 * np.sin(8 * ang + 2)
        self.pupil_shape = self.pupil_shape.astype(np.float32)

        self._make_skin()
        self._make_veins()
        self.jitter = rng.random((rows, cols)).astype(np.float32)
        self.full = pygame.Surface(self.size, depth=32)
        self.small = pygame.Surface((cols, rows), depth=32)
        self.text = pygame.Surface(self.size, depth=32)
        self.applied = {}
        self.apply(settings or default_settings())

    def apply(self, settings):
        """Update only what depends on the settings that changed."""
        old, self.applied = self.applied, dict(settings)
        changed = {k for k in settings if old.get(k) != settings[k]}
        if "iris_colour" in changed:
            ramp, dark, vein = PALETTES[settings["iris_colour"]][:3]
            self.iris = paint_iris(self.pattern, ramp, dark)
            self.vein_colour = np.array(vein, np.float32)
        if "skin_colour" in changed:
            self.skin_bright, self.skin_dark = (np.array(c, np.float32) for c in PALETTES[settings["skin_colour"]][3:])
        if "chars" in changed:
            self._make_glyphs(CHARSETS[settings["chars"]])
        if "skin_amount" in changed:
            self._spread_skin(settings["skin_amount"])
        self.iris_r = IRIS_R * settings["iris_size"]
        self.gain = 1.32 * settings["brightness"]

    def _make_glyphs(self, chars):
        """Pre-draw each character, sorted from emptiest to fullest."""
        pygame.font.init()
        font = pygame.font.SysFont("consolas,couriernew,dejavusansmono", self.ch * 4, bold=True)
        tiles = []
        for c in chars:
            glyph = font.render(c, True, (255, 255, 255), (0, 0, 0)).convert(32)
            glyph = pygame.transform.smoothscale(glyph, (self.cw, self.ch))
            tiles.append(pygame.surfarray.array3d(glyph)[..., 0].T.astype(np.float32))
        tiles.sort(key=lambda t: t.mean())
        tiles = np.stack(tiles)
        # A faint fill behind each character keeps the picture readable
        level = np.clip(62 + tiles * 1.15, 0, 255).astype(np.uint32)
        level[0] = 48
        self.glyphs = (level * 0x010101).transpose(0, 2, 1).copy()   # (character, x, y)

    def _make_skin(self):
        rng, rows, cols = self.rng, self.rows, self.cols
        big = value_noise(rng, rows, cols, 5, 6)
        mid = value_noise(rng, rows, cols, rows / 5, cols / 14)
        fine = value_noise(rng, rows, cols, rows / 1.5, cols / 5)
        grain = rng.random((rows, cols))
        # Bright patches gather in the lower left, like light on a cheek
        cheek = np.exp(-(((self.x + 0.72) / 0.42) ** 2 + ((self.yn - 0.62) / 0.36) ** 2))
        low = smoothstep(0.35, 1.0, self.yn)
        self.field = 0.30 * big + 0.30 * mid + 0.28 * fine + 0.12 * grain + 0.25 * cheek + 0.09 * low
        self.field += 0.05 * (self.yn < -0.6)
        self.lit = 0.55 + 0.45 * fine
        digits = value_noise(rng, rows, cols, 5, 9) > 0.6
        self.unlit = np.where(digits & (grain > 0.6), 0.36, 0.10 + 0.32 * big * mid + 0.05 * grain)
        # Column pattern used for the falling streaks during a blink
        column = rng.random(cols)
        clusters = value_noise(rng, 1, cols, 1, 11)[0] > 0.42
        self.rain_on = (column > 0.36) & clusters
        self.rain_speed = rng.uniform(25, 70, cols)
        self.rain_phase = rng.uniform(0, 60, cols)
        self.rain_reach = rng.uniform(0.62, 0.84, cols)

    def _spread_skin(self, amount):
        """amount 0-1: how much of the skin is covered in bright patches."""
        self.skin_on = self.field > (0.86 - 0.46 * amount if amount > 0 else 9)
        self.skin_level = np.where(self.skin_on, self.lit, self.unlit).astype(np.float32)

    def _make_veins(self):
        """Thin veins in the white of the eye, on a map wide enough to slide."""
        rng = self.rng
        self.pad = int(self.cols * 0.2)
        x = np.linspace(-1.4, 1.4, self.cols + 2 * self.pad)[None]
        veins = np.zeros((self.rows, x.shape[1]), np.float32)
        for side in (-1, 1):
            for _ in range(9):
                y0, slope = rng.uniform(-0.25, 0.4), rng.uniform(-0.7, 0.7)
                d = side * x - 0.98
                path = y0 + side * 0.08 + slope * d + 0.035 * np.sin(d * rng.uniform(9, 20) + rng.random() * 6)
                line = np.exp(-((self.yn - path) / 0.022) ** 2)
                fade = smoothstep(0.45, 0.8, side * x) * rng.uniform(0.55, 1.0)
                veins = np.maximum(veins, line * fade)
        self.veins = veins.astype(np.float32)

    def _eyeball(self, seen, inside, top, gx, gy, pupil):
        row, col = np.divmod(seen, self.cols)
        x, y, yn = self.x[0, col], self.y[row, 0], self.yn[row, 0]
        inside, top = inside.ravel()[seen], top[0, col]
        cx, cy = 0.02 + gx * GAZE_X, -0.03 + gy * GAZE_Y
        dx, dy = x - cx, y - cy
        iris_r = self.iris_r
        # Turning away from the viewer squeezes the iris slightly
        r = np.sqrt((dx / (1 - 0.10 * abs(gx))) ** 2 + (dy / (1 - 0.06 * abs(gy))) ** 2)
        ai = ((np.arctan2(dy, dx) / math.tau) % 1.0 * len(self.iris)).astype(np.int32) % len(self.iris)
        pr = min(PUPIL_R * pupil, iris_r * 0.85) * self.pupil_shape[ai]
        depth = np.clip((r - pr) / (iris_r - pr), 0, 1)
        iris = self.iris[ai, (depth * (self.iris.shape[1] - 1)).astype(np.int32)]
        iris = iris * (0.9 + 0.35 * smoothstep(-0.2, 0.4, dy))[..., None]

        shift = self.pad - int(round(gx * GAZE_X * 0.8 * self.cols / 2))
        veins = self.veins[row, col + shift]
        white = 1.0 - 0.75 * smoothstep(0.55, 1.0, np.abs(x + 0.02))
        white = white * (0.6 + 0.4 * smoothstep(0.0, 0.35, inside))
        sclera = np.array([186, 194, 206], np.float32) * white[..., None]
        sclera = sclera + (self.vein_colour - sclera) * (veins * 0.9)[..., None]

        edge = smoothstep(iris_r - 0.006, iris_r + 0.012, r)[..., None]
        ball = iris * (1 - edge) + sclera * edge
        ball *= (1 - 0.93 * np.exp(-((r - iris_r) / 0.018) ** 2))[..., None]
        ball *= (0.03 + 0.97 * smoothstep(-0.012, 0.022, r - pr))[..., None]
        # Shadow cast by the upper lid
        ball *= (0.35 + 0.65 * smoothstep(0.0, 0.22, yn - top))[..., None]
        gl = ((x - cx * 0.86 + 0.075) ** 2 + (y - cy * 0.86 + 0.055) ** 2)
        glint = np.exp(-gl / 0.0011) + 0.42 * np.exp(-gl / 0.0052)
        ball += (np.array([235, 240, 232], np.float32) * glint[..., None])
        return ball

    def _skin(self, closure, t):
        yn = self.yn
        level, on = self.skin_level, self.skin_on
        if closure > 0.03:
            fall = (np.arange(self.rows)[:, None] * 1.0 - t * self.rain_speed[None] + self.rain_phase[None]) % 60
            streak = self.rain_on[None] & (np.abs(yn) > self.rain_reach[None] + 0.35 * (1 - closure)) & (fall > 7)
            level = np.where(streak, 0.5 + 0.5 * (fall / 60), level)
            on = on | streak
        flicker = 0.88 + 0.12 * np.sin(t * 5 + self.jitter * 40)
        level = level * flicker
        rim = np.minimum(yn - self.top, self.bottom - yn)      # negative outside the open eye
        level = level * smoothstep(0.03, 0.30, -rim) + 0.05
        skin = np.where(on[..., None], self.skin_bright, self.skin_dark)
        return (skin * level[..., None]).astype(np.float32)

    def render(self, gx, gy, pupil, closure, t, bands=()):
        gx, gy, pupil = float(gx), float(gy), float(pupil)   # plain floats keep the maths in float32
        yn = self.yn
        # --- eyelids ---
        top = self.top + (self.meet - self.top) * closure
        bottom = self.bottom + (self.meet - self.bottom) * closure * 0.93
        inside = np.minimum(yn - top, bottom - yn)
        colour = self._skin(closure, t)
        seen = np.flatnonzero(inside > 0)       # only the visible part of the eyeball is computed
        if len(seen):
            opening = smoothstep(0.0, 0.035, inside.ravel()[seen])[:, None]
            ball = self._eyeball(seen, inside, top, gx, gy, pupil)
            flat = colour.reshape(-1, 3)
            flat[seen] = ball * opening + flat[seen] * (1 - opening)
        colour = np.clip(colour, 0, 255)

        # --- characters: fuller ones where it is brighter ---
        lum = colour.max(-1) / 255
        churn = (self.jitter + np.floor(t * 2.5 + self.jitter * 7) * 0.618) % 1.0
        n = len(self.glyphs)
        index = (np.sqrt(lum) * (n - 1) + (churn - 0.5) * 0.24 * n).astype(np.int32)
        index = np.clip(index, 1, n - 1)
        index[lum < 0.035] = 0
        colour = np.clip(colour * self.gain + 3, 0, 255).astype(np.uint8)

        # --- glitch: slide strips sideways, each colour by a different amount ---
        for y0, y1, off, split in bands:
            index[y0:y1] = np.roll(index[y0:y1], off, axis=1)
            for k, extra in enumerate((split, split // 2, -split)):
                colour[y0:y1, :, k] = np.roll(colour[y0:y1, :, k], off + extra, axis=1)

        # --- draw: big colour blocks multiplied by the character shapes ---
        pixels = self.glyphs.take(index.T, axis=0).transpose(0, 2, 1, 3).reshape(self.size)
        pygame.surfarray.blit_array(self.text, pixels)
        pygame.surfarray.blit_array(self.small, colour.transpose(1, 0, 2))
        pygame.transform.scale(self.small, self.size, self.full)
        self.full.blit(self.text, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
        return self.full


class Spring:
    def __init__(self, value, stiffness, damping=0.85):
        self.value, self.speed, self.k, self.d = value, 0.0, stiffness, damping

    def step(self, target, dt):
        self.speed += ((target - self.value) * self.k ** 2 - 2 * self.d * self.k * self.speed) * dt
        self.value += self.speed * dt


class Movement:
    """Decides where to look, when to blink and when to glitch."""
    CLOSE, HOLD, OPEN = 0.07, 0.035, 0.20

    def __init__(self, settings=None):
        self.settings = settings or default_settings()
        self.x, self.y, self.pupil = Spring(0, 15), Spring(0, 15), Spring(self.settings["pupil"], 7)
        self.time = 0.0
        self.pointer, self.last_move = None, -99.0
        self.wander, self.next_look = (0.0, 0.0), 1.0
        self.phase, self.closed, self.hold = "open", 0.0, 0.0
        self.last_blink, self.wait = 0.0, 0.6   # wait: random share of the auto-blink time
        self.next_glitch, self.glitch_end, self.next_bands = 1.5, 0.0, 0.0
        self.bands = []

    def blink(self):
        self.phase = "closing"
        self.last_blink, self.wait = self.time, random.uniform(0.6, 1.4)

    @property
    def closure(self):
        return float(smoothstep(0, 1, self.closed))

    def step(self, dt, pointer, rows, cols):
        """pointer: cursor relative to the window centre, 1.0 = window edge."""
        self.time += dt
        t, s = self.time, self.settings
        self.x.k = self.y.k = s["follow"]
        if self.pointer is None or math.dist(pointer, self.pointer) > 0.004:
            if self.pointer is not None:
                self.last_move = t
            self.pointer = pointer

        if t - self.last_move < 4.0 or s["idle"] == "Off":
            target = tuple(math.tanh(p * 1.25) for p in self.pointer)
        else:                                   # cursor idle: look around
            if t > self.next_look:
                self.wander = (random.uniform(-0.7, 0.7), random.uniform(-0.5, 0.5))
                self.next_look = t + random.uniform(0.7, 2.6)
            target = self.wander
        size = 1 + 0.035 * math.sin(t * 1.3) + 0.02 * math.sin(t * 3.1) + 0.10 * self.closed
        size += 0.07 * (1 - min(1, math.hypot(*target)))

        size *= s["pupil"]
        target = (target[0] * s["range"], target[1] * s["range"])

        for _ in range(4):                      # small steps keep the springs stable
            self.x.step(target[0], dt / 4)
            self.y.step(target[1], dt / 4)
            self.pupil.step(size, dt / 4)

        if s["auto_blink"] >= 0.5 and t > self.last_blink + s["auto_blink"] * self.wait:
            self.blink()
        if self.phase == "closing":
            self.closed = min(1, self.closed + dt * s["blink_speed"] / self.CLOSE)
            if self.closed == 1:
                self.phase, self.hold = "held", t + self.HOLD / s["blink_speed"]
        elif self.phase == "held" and t > self.hold:
            self.phase = "open"
        elif self.phase == "open":
            self.closed = max(0, self.closed - dt * s["blink_speed"] / self.OPEN)

        amount = s["glitch"]
        if amount < 0.05:
            self.bands, self.next_glitch = [], t + 0.3
        elif t > self.next_glitch:
            self.glitch_end = t + random.uniform(0.12, 0.35)
            self.next_glitch = self.glitch_end + random.uniform(1.2, 3.5) / amount
        if t > self.glitch_end:
            self.bands = []
        elif t > self.next_bands:
            self.next_bands = t + 0.05
            self.bands = []
            for _ in range(max(1, round(random.randint(3, 8) * amount))):
                y0 = random.randrange(rows)
                off = int(random.gauss(0, 0.02) * cols)
                split = random.choice([0, 1, 2, 4]) * random.choice([-1, 1])
                self.bands.append((y0, min(rows, y0 + random.randint(1, max(2, rows // 9))), off, split))


def cursor_position(size):
    """Cursor relative to the window centre; on Windows this also works outside it."""
    px, py = pygame.mouse.get_pos()
    if sys.platform == "win32":
        point = (ctypes.c_long * 2)()
        hwnd = pygame.display.get_wm_info().get("window")
        if hwnd and ctypes.windll.user32.GetCursorPos(point):
            ctypes.windll.user32.ScreenToClient(ctypes.c_void_p(hwnd), point)
            px, py = point[0], point[1]
    return (px / size[0] * 2 - 1, py / size[1] * 2 - 1)


class Menu:
    """Options panel drawn on top of the eye."""
    WIDTH = 350

    def __init__(self, settings):
        self.settings = settings
        self.visible = False
        self.dragging = None
        self.areas = []                         # (rectangle, action, details) of everything clickable
        self.panel = pygame.Rect(0, 0, 0, 0)
        self.fonts = {}

    def font(self, size, bold=False):
        if (size, bold) not in self.fonts:
            self.fonts[size, bold] = pygame.font.SysFont("segoeui,arial,dejavusans", size, bold=bold)
        return self.fonts[size, bold]

    def handle(self, event):
        """Returns True when the menu used the event, so it is not also a blink."""
        if not self.visible:
            return False
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and self.panel.collidepoint(event.pos):
            for rect, action, info in self.areas:
                if rect.collidepoint(event.pos):
                    if action == "slider":
                        self.dragging = (rect, info)
                        self.drag(event.pos[0])
                    elif action == "choice":
                        self.settings[info[0]] = info[1]
                    elif action == "reset":
                        self.settings.update(default_settings())
                    elif action == "random":
                        self.settings.update(random_settings())
                    elif action == "close":
                        self.visible = False
                    break
            save_settings(self.settings)
            return True
        if event.type == pygame.MOUSEMOTION and self.dragging:
            self.drag(event.pos[0])
            return True
        if event.type == pygame.MOUSEBUTTONUP and event.button == 1 and self.dragging:
            self.dragging = None
            save_settings(self.settings)
            return True
        return False

    def drag(self, mouse_x):
        rect, (key, _, lo, hi, default, _) = self.dragging
        value = lo + (hi - lo) * min(1, max(0, (mouse_x - rect.x) / rect.w))
        if isinstance(default, int):
            value = round(value)
        elif abs(value - default) < (hi - lo) * 0.015:
            value = default                     # easy to land back on the default
        self.settings[key] = value

    def draw(self, screen):
        if not self.visible:
            return
        sw, sh = screen.get_size()
        k = min(1.0, (sh - 20) / 640, (sw - 20) / self.WIDTH)
        px = lambda v: max(1, int(v * k))
        width, pad = px(self.WIDTH), px(18)
        text = self.font(max(8, px(15)))
        accent = PALETTES[self.settings["iris_colour"]][0][2]
        self.panel = pygame.Rect(sw - width - 10, 10, width, px(640))
        shade = pygame.Surface(self.panel.size, pygame.SRCALPHA)
        pygame.draw.rect(shade, (10, 10, 14, 228), shade.get_rect(), border_radius=px(10))
        pygame.draw.rect(shade, (*accent, 150), shade.get_rect(), 1, border_radius=px(10))
        screen.blit(shade, self.panel)
        self.areas = []
        mouse = pygame.mouse.get_pos()
        left, right, y = self.panel.x + pad, self.panel.right - pad, self.panel.y + px(12)

        def write(words, x, top, colour=(222, 222, 228), font=text, align="left"):
            image = font.render(words, True, colour)
            screen.blit(image, image.get_rect(**{"top" + align: (x, top)}))

        write("Options", left, y, font=self.font(max(9, px(19)), True))
        write("Close (M)", right, y + px(4), (150, 150, 160), align="right")
        self.areas.append((pygame.Rect(right - px(80), y, px(80), px(26)), "close", None))
        y += px(38)

        for key, label, options, _ in CHOICES:
            write(label, left, y)
            if options == list(PALETTES):       # colour swatches
                write(self.settings[key], right, y, (150, 150, 160), align="right")
                y += px(23)
                step = (right - left) / len(options)
                for i, name in enumerate(options):
                    rect = pygame.Rect(int(left + i * step), y, int(step) - px(6), px(22))
                    pygame.draw.rect(screen, PALETTES[name][0][2], rect, border_radius=px(5))
                    if self.settings[key] == name:
                        pygame.draw.rect(screen, (255, 255, 255), rect.inflate(px(6), px(6)), 2, border_radius=px(7))
                    self.areas.append((rect, "choice", (key, name)))
                y += px(33)
            else:                               # text buttons
                on_off = len(options) == 2
                if not on_off:
                    y += px(23)
                step = px(48) if on_off else (right - left) / len(options)
                start = right - 2 * step if on_off else left
                for i, name in enumerate(options):
                    rect = pygame.Rect(int(start + i * step), y, int(step) - px(4), px(23))
                    chosen = self.settings[key] == name
                    fill = accent if chosen else ((58, 58, 68) if rect.collidepoint(mouse) else (38, 38, 46))
                    pygame.draw.rect(screen, fill, rect, border_radius=px(5))
                    ink = (12, 12, 14) if chosen and sum(accent) > 330 else (235, 235, 240)
                    image = self.font(max(8, px(13))).render(name, True, ink)
                    screen.blit(image, image.get_rect(center=rect.center))
                    self.areas.append((rect, "choice", (key, name)))
                y += px(34)

        for slider in SLIDERS:
            key, label, lo, hi, _, shown = slider
            value = self.settings[key]
            off = (key == "auto_blink" and value < 0.5) or (key == "glitch" and value < 0.05)
            write(label, left, y)
            write("Off" if off else shown.format(value), right, y, (150, 150, 160), align="right")
            bar = pygame.Rect(left + px(128), y, right - left - px(186), px(22))
            line = pygame.Rect(bar.x, bar.centery - px(2), bar.w, px(4))
            knob = bar.x + int((value - lo) / (hi - lo) * bar.w)
            pygame.draw.rect(screen, (58, 58, 68), line, border_radius=2)
            pygame.draw.rect(screen, accent, (line.x, line.y, knob - line.x, line.h), border_radius=2)
            pygame.draw.circle(screen, (240, 240, 245), (knob, bar.centery), px(7))
            self.areas.append((bar, "slider", slider))
            y += px(32)

        half = (right - left - px(8)) // 2
        for i, (label, action) in enumerate((("Randomize", "random"), ("Reset to defaults", "reset"))):
            rect = pygame.Rect(left + i * (half + px(8)), y + px(4), half, px(28))
            fill = (58, 58, 68) if rect.collidepoint(mouse) else (38, 38, 46)
            pygame.draw.rect(screen, fill, rect, border_radius=px(5))
            image = text.render(label, True, (235, 235, 240))
            screen.blit(image, image.get_rect(center=rect.center))
            self.areas.append((rect, action, None))


def main():
    parser = argparse.ArgumentParser(description="ASCII eye that follows the cursor and blinks on click")
    parser.add_argument("--cell", type=int, help="character width in pixels, 3 to 14")
    args = parser.parse_args()
    settings = load_settings()
    if args.cell:
        settings["cell"] = min(14, max(3, args.cell))

    if sys.platform == "win32":                 # sharp pixels on scaled displays
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except (AttributeError, OSError):
            pass
    pygame.display.init()
    desk_w, desk_h = pygame.display.get_desktop_sizes()[0]
    width = min(1300, int(desk_w * 0.8), int(desk_h * 0.8 * 1.5))
    windowed = (width, int(width / 1.5))
    screen = pygame.display.set_mode(windowed, pygame.RESIZABLE)
    pygame.display.set_caption("ASCII Eye  -  press M for options")
    pygame.font.init()
    clock, movement, menu, fullscreen = pygame.time.Clock(), Movement(settings), Menu(settings), False
    eye, built_for = None, None

    while True:
        dt = min(clock.tick(60) / 1000, 0.05)
        for event in pygame.event.get():
            if event.type == pygame.QUIT or (event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE):
                save_settings(settings)
                pygame.quit()
                return
            if menu.handle(event):
                continue
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                movement.blink()
            if (event.type == pygame.MOUSEBUTTONDOWN and event.button == 3) or (
                    event.type == pygame.KEYDOWN and event.key == pygame.K_m):
                menu.visible, menu.dragging = not menu.visible, None
            if event.type == pygame.KEYDOWN and event.key == pygame.K_f:
                fullscreen = not fullscreen
                screen = (pygame.display.set_mode((0, 0), pygame.FULLSCREEN) if fullscreen
                          else pygame.display.set_mode(windowed, pygame.RESIZABLE))
        screen = pygame.display.get_surface()
        size = screen.get_size()
        if min(size) < 50:                      # minimised
            continue
        cell = settings["cell"]
        if eye is None or (size, cell) != built_for and not menu.dragging:
            # Larger windows get larger characters, so the speed stays the same
            eye = Eye(*size, max(cell, round(cell * size[0] / 1500)), settings)
            built_for = (size, cell)
        elif settings != eye.applied:
            eye.apply(settings)
        movement.step(dt, cursor_position(size), eye.rows, eye.cols)
        frame = eye.render(movement.x.value, movement.y.value, movement.pupil.value,
                           movement.closure, movement.time, movement.bands)
        screen.fill((12, 2, 4))
        screen.blit(frame, ((size[0] - eye.size[0]) // 2, (size[1] - eye.size[1]) // 2))
        menu.draw(screen)
        pygame.display.flip()


if __name__ == "__main__":
    main()
