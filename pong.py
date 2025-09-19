import math
import random
from collections import deque
import pygame

# Try NumPy; used for glass refraction and chiptune synthesis.
try:
    import numpy as np
    HAS_NUMPY = True
except Exception:
    HAS_NUMPY = False
    np = None

# -------------------------------
# Config
# -------------------------------
WIN_W, WIN_H = 960, 540
FPS = 60

# Classic
BG_COLOR = (18, 23, 33)
FG_COLOR = (235, 240, 255)   # ball core + score
DASH_COLOR = (255, 255, 255, 40)

# Synthwave palette
NEON_CYAN    = (0, 255, 255)
NEON_MAGENTA = (255, 43, 214)
NEON_PURPLE  = (180, 0, 255)
NEON_BLUE    = (0, 180, 255)
SUN_TOP      = (255, 210, 90)   # sun gradient
SUN_BOTTOM   = (255, 80, 170)

# Paddles (neon theme defaults)
PADDLE_W = 14
PADDLE_H_FRAC = 0.18
PADDLE_SPEED = 520.0
PADDLE1_COLOR = NEON_CYAN      # left - cyan
PADDLE2_COLOR = NEON_MAGENTA   # right - magenta

# Ball (small)
BALL_RADIUS = 6
BALL_SPEED = 360.0

# Glass/Lens effect (scaled for smaller ball)
LENS_RADIUS = 48              # refraction lens size around ball
LENS_STRENGTH = 12.0          # 8..20 looks good (NumPy path)
LENS_EDGE_FADE = (0.85, 1.00) # inner, outer edge smoothing
HIGHLIGHT_STRENGTH = 0.35
RIPPLE_FREQ = 6.0
RIPPLE_AMPL = 0.35

# Right paddle AI
AI_ENABLED = True
AI_MODE = "medium"  # "easy" | "medium" | "hard"
AI_PRESETS = {
    "easy":   {"speed_mult": 0.95, "reaction": 0.25, "error": 50},
    "medium": {"speed_mult": 1.15, "reaction": 0.12, "error": 24},
    "hard":   {"speed_mult": 1.40, "reaction": 0.07, "error": 8},
}

# Theme toggles (global; modified in main)
THEME_SYNTH   = True
SHOW_GRID     = True
SHOW_SCANLINES= True
SHOW_TRAILS   = True

# Title music defaults
MUSIC_BPM     = 108
MUSIC_VOL     = 0.55  # 0..1
MUSIC_ENABLED = True  # can be toggled with 'M'

# -------------------------------
# Simple drawing helpers
# -------------------------------
def draw_center_dashes(surf, color=(255, 255, 255, 50), dash_len=14, gap=10, width=3):
    cx = surf.get_width() // 2
    y = 0
    dash_color = color[:3]
    for _ in range((surf.get_height() // (dash_len + gap)) + 2):
        rect = pygame.Rect(cx - width // 2, y, width, dash_len)
        tmp = pygame.Surface(rect.size, pygame.SRCALPHA)
        tmp.fill((*dash_color, color[3] if len(color) == 4 else 80))
        surf.blit(tmp, rect.topleft)
        y += dash_len + gap

def draw_ball_glow(target_surf, center, radius, color=(255, 120, 220), alpha=40):
    cx, cy = center
    glow_r = int(radius * 3.8)
    surf = pygame.Surface((glow_r * 2 + 2, glow_r * 2 + 2), pygame.SRCALPHA)
    for i in range(glow_r, 0, -2):
        a = int(alpha * (i / glow_r) ** 2)
        if a <= 0:
            continue
        pygame.draw.circle(surf, (*color, a), (glow_r + 1, glow_r + 1), i)
    target_surf.blit(surf, (cx - glow_r - 1, cy - glow_r - 1), special_flags=pygame.BLEND_RGBA_ADD)

def draw_translucent_ball(target_surf, center, radius, color=(245, 250, 255, 110)):
    cx, cy = center
    d = radius * 2 + 2
    surf = pygame.Surface((d, d), pygame.SRCALPHA)
    pygame.draw.circle(surf, color, (d // 2, d // 2), radius)
    pygame.draw.circle(surf, (255, 255, 255, 200), (int(d * 0.38), int(d * 0.62)), max(1, radius // 5))
    target_surf.blit(surf, (cx - d // 2, cy - d // 2))

def draw_neon_rect_glow(target, rect, color, strength=140, passes=4):
    """Glow around a rect by drawing inflated translucent rects (additive)."""
    for i in range(passes, 0, -1):
        inf = i * 4
        a = max(8, int(strength * (i / passes) ** 2))
        glow = pygame.Surface((rect.width + inf*2, rect.height + inf*2), pygame.SRCALPHA)
        glow.fill((*color, a))
        target.blit(glow, (rect.x - inf, rect.y - inf), special_flags=pygame.BLEND_RGBA_ADD)

def draw_scanlines_overlay(target, alpha=26, spacing=2):
    w, h = target.get_size()
    overlay = pygame.Surface((w, h), pygame.SRCALPHA)
    dark = (0, 0, 0, alpha)
    for y in range(0, h, spacing):
        pygame.draw.line(overlay, dark, (0, y), (w, y))
    target.blit(overlay, (0, 0))

def draw_sun(surf, center, radius, t):
    """Neon synth sun with banded stripes."""
    cx, cy = center
    sun = pygame.Surface((radius * 2, radius * 2), pygame.SRCALPHA)
    for r in range(radius, 0, -1):
        k = r / radius
        col = (
            int(SUN_BOTTOM[0] * (1 - k) + SUN_TOP[0] * k),
            int(SUN_BOTTOM[1] * (1 - k) + SUN_TOP[1] * k),
            int(SUN_BOTTOM[2] * (1 - k) + SUN_TOP[2] * k),
            255
        )
        pygame.draw.circle(sun, col, (radius, radius), r)
    stripe_h = max(2, radius // 15)
    gap = stripe_h
    offset = int((math.sin(t * 0.6) * 0.5 + 0.5) * gap)
    for y in range(radius // 3, radius * 2, stripe_h + gap):
        pygame.draw.rect(sun, (0, 0, 0, 80), (0, y + offset, radius * 2, stripe_h))
    surf.blit(sun, (cx - radius, cy - radius), special_flags=pygame.BLEND_PREMULTIPLIED)

def draw_neon_grid(surf, t, vp_x=None, vp_y=None, line_color=(0, 255, 255, 90),
                   hlines=16, vlines=18, curve_power=1.8):
    w, h = surf.get_size()
    if vp_x is None: vp_x = w // 2
    if vp_y is None: vp_y = int(h * 0.38)

    grid = pygame.Surface((w, h), pygame.SRCALPHA)
    for i in range(1, hlines + 1):
        u = i / hlines
        y = int(vp_y + ((u ** curve_power) * (h - vp_y)))
        pygame.draw.aaline(grid, line_color, (0, y), (w, y))
    for i in range(vlines + 1):
        x = int(i * (w / vlines))
        pygame.draw.aaline(grid, line_color, (x, h), (vp_x, vp_y))
    pulse = 10 + int(10 * (math.sin(t * 2.0) * 0.5 + 0.5))
    blur = pygame.Surface((w, h), pygame.SRCALPHA)
    blur.blit(grid, (0, 0))
    grid.set_alpha(140)
    blur.set_alpha(pulse)
    surf.blit(grid, (0, 0), special_flags=pygame.BLEND_RGBA_ADD)
    surf.blit(blur, (0, 0), special_flags=pygame.BLEND_RGBA_ADD)

def draw_synth_background(scene, t, show_grid=True):
    w, h = scene.get_size()
    scene.fill((10, 6, 16))
    for i in range(80):
        k = i / 80.0
        col = (int(20 + 30 * k), int(8 + 12 * k), int(40 + 70 * k))
        pygame.draw.rect(scene, col, (0, int(h * 0.32) + int(k * h * 0.68), w, max(1, h // 200)))
    draw_sun(scene, (w // 2, int(h * 0.36)), int(h * 0.16), t)
    if show_grid:
        draw_neon_grid(scene, t, vp_x=w // 2, vp_y=int(h * 0.38),
                       line_color=(0, 255, 255, 90), hlines=16, vlines=18, curve_power=1.7)

def neon_text(surface, text, pos, color, glow_color=None, font=None):
    if font is None:
        font = pygame.font.SysFont(None, 48)
    if glow_color is None:
        glow_color = color
    for r, a in [(6, 90), (3, 140)]:
        s = font.render(text, True, glow_color)
        glow = pygame.Surface((s.get_width()+r*2, s.get_height()+r*2), pygame.SRCALPHA)
        for dx, dy in [(-r,0),(r,0),(0,-r),(0,r),(-r,-r),(r,r),(-r,r),(r,-r)]:
            glow.blit(s, (dx + r, dy + r))
        glow.set_alpha(a)
        surface.blit(glow, (pos[0]-r, pos[1]-r), special_flags=pygame.BLEND_RGBA_ADD)
    s = font.render(text, True, color)
    surface.blit(s, pos)

# -------------------------------
# Glass effect (NumPy path, robust upload) + fallback
# -------------------------------
def _smoothstep(edge0, edge1, x):
    denom = (edge1 - edge0) if (edge1 - edge0) != 0 else 1e-6
    t = np.clip((x - edge0) / denom, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)

def lens_warp_blit_numpy(scene_surf, target_surf, center, radius, strength, t):
    cx, cy = center
    w, h = scene_surf.get_size()
    R = int(max(8, radius))
    x0 = max(0, int(cx - R)); y0 = max(0, int(cy - R))
    x1 = min(w, int(cx + R)); y1 = min(h, int(cy + R))
    if x1 <= x0 or y1 <= y0: return
    roi_w = x1 - x0; roi_h = y1 - y0
    src_sub = scene_surf.subsurface((x0, y0, roi_w, roi_h)).copy()
    src_rgb_wh3 = pygame.surfarray.array3d(src_sub)
    src_rgb = np.transpose(src_rgb_wh3, (1, 0, 2)).astype(np.uint8)
    y_grid, x_grid = np.mgrid[0:roi_h, 0:roi_w]
    cx_roi = cx - x0; cy_roi = cy - y0
    dx = x_grid - cx_roi; dy = y_grid - cy_roi
    r = np.sqrt(dx * dx + dy * dy)
    inv_r = 1.0 / (r + 1e-6); ux = dx * inv_r; uy = dy * inv_r
    sigma = R * 0.9
    base_fall = np.exp(-(r * r) / (2.0 * sigma * sigma))
    ripple = np.sin(t * RIPPLE_FREQ + (y_grid * 0.03)) * 0.5 + 0.5
    ripple_term = RIPPLE_AMPL * ripple * np.exp(-r / (R * 1.2))
    disp = (strength * base_fall) + ripple_term
    src_x = x_grid - ux * disp; src_y = y_grid - uy * disp
    src_xi = np.clip(np.rint(src_x), 0, roi_w - 1).astype(np.int32)
    src_yi = np.clip(np.rint(src_y), 0, roi_h - 1).astype(np.int32)
    warped = src_rgb[src_yi, src_xi]
    edge_alpha = 1.0 - _smoothstep(R * LENS_EDGE_FADE[0], R * LENS_EDGE_FADE[1], r)
    alpha = (np.clip(edge_alpha, 0.0, 1.0) * 255.0).astype(np.uint8)
    out_rgba = np.zeros((roi_h, roi_w, 4), dtype=np.uint8)
    out_rgba[:, :, :3] = warped
    out_rgba[:, :, 3] = np.where(r <= R, alpha, 0)
    lens_surf = pygame.image.frombuffer(out_rgba.tobytes(), (roi_w, roi_h), "RGBA").convert_alpha()
    target_surf.blit(lens_surf, (x0, y0))
    if HIGHLIGHT_STRENGTH > 0.0:
        ring = np.clip(1.0 - _smoothstep(R * 0.90, R * 1.02, r), 0.0, 1.0)
        ring_rgba = np.zeros((roi_h, roi_w, 4), dtype=np.uint8)
        ring_rgba[:, :, 0] = (230 * ring).astype(np.uint8)
        ring_rgba[:, :, 1] = (245 * ring).astype(np.uint8)
        ring_rgba[:, :, 2] = (255 * ring).astype(np.uint8)
        ring_rgba[:, :, 3] = (ring * 255.0 * HIGHLIGHT_STRENGTH).astype(np.uint8)
        ring_surf = pygame.image.frombuffer(ring_rgba.tobytes(), (roi_w, roi_h), "RGBA").convert_alpha()
        target_surf.blit(ring_surf, (x0, y0), special_flags=pygame.BLEND_RGBA_ADD)

def lens_warp_blit_fallback(scene_surf, target_surf, center, radius, t):
    cx, cy = center
    w, h = scene_surf.get_size()
    R = int(max(8, radius))
    x0 = max(0, int(cx - R)); y0 = max(0, int(cy - R))
    x1 = min(w, int(cx + R)); y1 = min(h, int(cy + R))
    if x1 <= x0 or y1 <= y0: return
    roi_w = x1 - x0; roi_h = y1 - y0
    mag = 1.04 + 0.01 * math.sin(t * RIPPLE_FREQ)
    up_w = max(2, int(roi_w * mag)); up_h = max(2, int(roi_h * mag))
    roi = scene_surf.subsurface((x0, y0, roi_w, roi_h))
    up = pygame.transform.smoothscale(roi, (up_w, up_h))
    up_x = x0 - (up_w - roi_w) // 2; up_y = y0 - (up_h - roi_h) // 2
    mask = pygame.Surface((roi_w, roi_h), pygame.SRCALPHA)
    feather = max(3, int(R * 0.15))
    for r in range(R, R - feather, -1):
        a = int(255 * (r - (R - feather)) / float(feather))
        pygame.draw.circle(mask, (255, 255, 255, a), (roi_w // 2, roi_h // 2), min(r, min(roi_w, roi_h) // 2))
    tmp = pygame.Surface((roi_w, roi_h), pygame.SRCALPHA)
    tmp.blit(up, (-(up_x - x0), -(up_y - y0)))
    tmp.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    target_surf.blit(tmp, (x0, y0))
    if HIGHLIGHT_STRENGTH > 0.0:
        ring = pygame.Surface((roi_w, roi_h), pygame.SRCALPHA)
        pygame.draw.circle(ring, (230, 245, 255, int(255 * 0.25 * HIGHLIGHT_STRENGTH)),
                           (roi_w // 2, roi_h // 2), min(R, min(roi_w, roi_h) // 2), 2)
        target_surf.blit(ring, (x0, y0), special_flags=pygame.BLEND_RGBA_ADD)

def lens_warp_blit(scene_surf, target_surf, center, radius, strength, t):
    if HAS_NUMPY:
        lens_warp_blit_numpy(scene_surf, target_surf, center, radius, strength, t)
    else:
        lens_warp_blit_fallback(scene_surf, target_surf, center, radius, t)

# -------------------------------
# Chiptune music (procedural, NumPy)
# -------------------------------
def midi_note_to_freq(m):
    return 440.0 * (2.0 ** ((m - 69) / 12.0))

def build_chiptune_loop(bpm=108, bars=2, sr=44100):
    """Return a pygame.mixer.Sound with a looping chiptune (square lead, bass, simple drums)."""
    if not HAS_NUMPY:
        return None
    beat = 60.0 / bpm
    beats_per_bar = 4
    total_beats = bars * beats_per_bar
    T = total_beats * beat
    N = int(T * sr)
    t = np.arange(N) / sr

    # Mix buffers
    lead = np.zeros(N, dtype=np.float32)
    bass = np.zeros(N, dtype=np.float32)
    kick = np.zeros(N, dtype=np.float32)
    snare= np.zeros(N, dtype=np.float32)
    hat  = np.zeros(N, dtype=np.float32)

    def add_note(buf, freq, start_beat, dur_beats, vol=0.35, duty=0.5, a=0.005, d=0.04, s=0.65, r=0.04, wave="square"):
        start = int(start_beat * beat * sr)
        length = int(dur_beats * beat * sr)
        if start >= N or length <= 0: return
        end = min(N, start + length)
        n = end - start
        tt = np.arange(n) / sr
        # ADSR envelope
        na = int(a * sr); nd = int(d * sr); nr = int(r * sr)
        env = np.ones(n, dtype=np.float32)
        if na > 0:
            env[:min(na, n)] = np.linspace(0.0, 1.0, min(na, n), dtype=np.float32)
        if nd > 0 and n > na:
            k = min(nd, n - na)
            env[na:na+k] = np.linspace(1.0, s, k, dtype=np.float32)
            env[na+k:] = s
        # simple release on tail
        if nr > 0:
            tail = min(nr, n)
            env[-tail:] *= np.linspace(1.0, 0.0, tail, dtype=np.float32)

        # Wave
        if wave == "square":
            w = np.sign(np.sin(2*np.pi*freq*tt)).astype(np.float32)
        elif wave == "pulse25":
            # 25% duty pulse (more NES-like)
            phase = (freq * tt) % 1.0
            w = (phase < 0.25).astype(np.float32) * 2.0 - 1.0
        elif wave == "triangle":
            phase = (freq * tt) % 1.0
            w = (2.0 * np.abs(2.0 * phase - 1.0) - 1.0).astype(np.float32)
        else:  # sine
            w = np.sin(2*np.pi*freq*tt).astype(np.float32)

        buf[start:end] += (w * env * vol).astype(np.float32)

    # Pattern (A minor-ish): lead arpeggio 1/8 notes, bass on quarters
    root = 69 - 12  # A4->A3 base
    arp = [0, 7, 12, 7, 0, 7, 12, 7]  # A, E, A', E ...
    lead_scale = [0, 2, 3, 5, 7, 8, 10]  # natural minor degrees

    # Lead over 2 bars: 16 eighth notes
    for i in range(16):
        deg = arp[i % len(arp)]
        # add some melodic movement
        deg += random.choice([0, 2, -2, 0])
        note = root + 12 + deg  # higher octave
        f = midi_note_to_freq(note)
        add_note(lead, f, start_beat=i*0.5, dur_beats=0.45, vol=0.25, duty=0.25, wave="pulse25")

    # Bass: roots on 1/4 notes: A A F G (Am, F, G, E often fits; we’ll do A F G E feel)
    bass_seq = [0, -5, -3, -7]  # intervals from root in semitones (A, F, G, E shapes)
    for bar in range(bars):
        for beat_idx in range(4):
            interval = bass_seq[beat_idx % len(bass_seq)]
            note = root + interval - 12  # lower octave
            f = midi_note_to_freq(note)
            add_note(bass, f, start_beat=bar*4 + beat_idx, dur_beats=0.95, vol=0.22, duty=0.5, wave="square")

    # Drums
    # Kick: on every beat
    for b in range(total_beats):
        start = int(b * beat * sr)
        n = int(0.12 * sr)
        if start >= N: break
        end = min(N, start + n)
        tt = np.arange(end - start) / sr
        # downward pitch sine
        f0 = 110.0; f1 = 45.0
        f = f1 + (f0 - f1) * np.exp(-tt * 24)
        phase = 2*np.pi * np.cumsum(f) / sr
        env = np.exp(-tt * 28)
        kick[start:end] += 0.7 * np.sin(phase) * env

    # Snare: beats 2 and 4
    for b in [1, 3, 5, 7]:
        start = int(b * beat * sr)
        n = int(0.12 * sr)
        if start >= N: break
        end = min(N, start + n)
        tt = np.arange(end - start) / sr
        noise = (np.random.rand(end - start).astype(np.float32) * 2 - 1)
        env = np.exp(-tt * 30)
        snare[start:end] += 0.35 * noise * env

    # Hi-hat: 1/8 notes
    for i in range(total_beats * 2):
        start = int((i * 0.5) * beat * sr)
        n = int(0.04 * sr)
        if start >= N: break
        end = min(N, start + n)
        tt = np.arange(end - start) / sr
        noise = (np.random.rand(end - start).astype(np.float32) * 2 - 1)
        env = np.exp(-tt * 80)
        hat[start:end] += 0.18 * noise * env

    # Mix & normalize (soft limiter)
    mix = lead + bass + kick + snare + hat
    peak = np.max(np.abs(mix)) + 1e-6
    mix = (mix / peak) * 0.9
    # to int16
    pcm = (mix * 32767.0).astype(np.int16)
    return pygame.mixer.Sound(buffer=pcm.tobytes())

# -------------------------------
# AI helpers
# -------------------------------
def reflect_y_over_bounds(y, vy, top, bottom, dt):
    y_new = y + vy * dt
    while True:
        if y_new < top:
            y_new = top + (top - y_new); vy = -vy
        elif y_new > bottom:
            y_new = bottom - (y_new - bottom); vy = -vy
        else:
            break
    return y_new, vy

def predict_ball_y(ball_pos, ball_vel, target_x, top, bottom, radius):
    bx, by = ball_pos
    vx, vy = ball_vel
    if abs(vx) < 1e-3:
        return None
    time_to_x = (target_x - bx) / vx
    if time_to_x <= 0:
        return None
    y = by
    top_bound = top + radius
    bottom_bound = bottom - radius
    y, vy = reflect_y_over_bounds(y, vy, top_bound, bottom_bound, time_to_x)
    return y

# -------------------------------
# Game
# -------------------------------
def main():
    global THEME_SYNTH, SHOW_GRID, SHOW_SCANLINES, SHOW_TRAILS, MUSIC_VOL, MUSIC_ENABLED

    # Init audio first (recommended)
    try:
        pygame.mixer.pre_init(44100, -16, 1, 512)
    except Exception:
        pass

    pygame.init()
    pygame.display.set_caption("Liquid Glass Pong - Synthwave (Title + Chiptune)")
    screen = pygame.display.set_mode((WIN_W, WIN_H), pygame.SCALED | pygame.RESIZABLE, vsync=1)
    clock = pygame.time.Clock()
    font_title = pygame.font.SysFont(None, 96)
    font_sub   = pygame.font.SysFont(None, 36)
    font_big   = pygame.font.SysFont(None, 48)
    font_small = pygame.font.SysFont(None, 24)

    # Paddles
    paddle_h = max(80, int(WIN_H * PADDLE_H_FRAC))
    p1 = pygame.Rect(30, WIN_H // 2 - paddle_h // 2, PADDLE_W, paddle_h)
    p2 = pygame.Rect(WIN_W - 30 - PADDLE_W, WIN_H // 2 - paddle_h // 2, PADDLE_W, paddle_h)

    # Trails (keep last N positions)
    p1_trail = deque(maxlen=8)
    p2_trail = deque(maxlen=8)

    # Ball
    ball = pygame.Vector2(WIN_W / 2, WIN_H / 2)
    ball_v = pygame.Vector2(0, 0)
    ball_pending_v = pygame.Vector2(0, 0)  # used during countdown
    ball_r = BALL_RADIUS

    score1 = 0
    score2 = 0
    paused = False
    t = 0.0

    # AI state
    ai_enabled = AI_ENABLED
    ai_mode = AI_MODE
    ai_timer = 0.0
    ai_target_y = WIN_H / 2
    rng = random.Random()

    # Title/State
    state = "TITLE"            # "TITLE" -> "COUNTDOWN" -> "PLAY"
    countdown_time = 0.0       # seconds (3..0)

    # --- Music ---
    music_sound = None
    music_channel = None
    if MUSIC_ENABLED:
        try:
            pygame.mixer.init()
            if HAS_NUMPY:
                music_sound = build_chiptune_loop(MUSIC_BPM, bars=2, sr=44100)
                if music_sound:
                    music_channel = pygame.mixer.find_channel()
                    if music_channel is None:
                        music_channel = pygame.mixer.Channel(0)
                    music_channel.set_volume(MUSIC_VOL)
                    music_channel.play(music_sound, loops=-1, fade_ms=800)
            else:
                # If no NumPy, leave music off (we'll warn on HUD)
                MUSIC_ENABLED = False
        except Exception:
            MUSIC_ENABLED = False
            music_sound = None
            music_channel = None

    def music_fadeout(ms=400):
        if MUSIC_ENABLED and music_channel and music_channel.get_busy():
            music_channel.fadeout(ms)

    def music_resume():
        if MUSIC_ENABLED and music_channel and music_sound:
            music_channel.play(music_sound, loops=-1, fade_ms=600)
            music_channel.set_volume(MUSIC_VOL)

    def prepare_serve(direction):
        nonlocal ball, ball_v, ball_pending_v
        ball.xy = (WIN_W / 2, WIN_H / 2)
        ang = rng.uniform(-0.55, 0.55)
        spd = BALL_SPEED + (score1 + score2) * 8.0
        ball_pending_v.x = direction * spd * (0.85 + 0.3 * rng.random())
        ball_pending_v.y = spd * math.sin(ang)
        ball_v.xy = (0.0, 0.0)  # hold until countdown finishes

    def start_countdown():
        nonlocal state, countdown_time
        prepare_serve(rng.choice([-1, 1]))
        countdown_time = 3.0
        state = "COUNTDOWN"
        music_fadeout(400)

    def start_game_now():
        nonlocal state, ball_v
        ball_v.xy = (ball_pending_v.x, ball_pending_v.y)
        state = "PLAY"

    running = True
    while running:
        dt = clock.tick(FPS) / 1000.0
        t += dt

        # Events
        for e in pygame.event.get():
            if e.type == pygame.QUIT:
                running = False
            elif e.type == pygame.VIDEORESIZE:
                pass
            elif e.type == pygame.KEYDOWN:
                if e.key == pygame.K_ESCAPE:
                    if state in ("PLAY", "COUNTDOWN"):
                        score1 = score2 = 0
                        p1.y = WIN_H // 2 - p1.height // 2
                        p2.y = WIN_H // 2 - p2.height // 2
                        ball.xy = (WIN_W / 2, WIN_H / 2)
                        ball_v.xy = (0, 0)
                        state = "TITLE"
                        if MUSIC_ENABLED:
                            music_resume()
                    else:
                        running = False
                elif e.key == pygame.K_SPACE and state == "PLAY":
                    paused = not paused
                elif e.key == pygame.K_r and state == "PLAY":
                    score1 = 0
                    score2 = 0
                    start_countdown()
                    countdown_time = 2.0
                elif e.key == pygame.K_RETURN and state == "TITLE":
                    start_countdown()
                elif e.key == pygame.K_a:
                    ai_enabled = not ai_enabled
                elif e.key == pygame.K_1:
                    ai_mode = "easy"
                elif e.key == pygame.K_2:
                    ai_mode = "medium"
                elif e.key == pygame.K_3:
                    ai_mode = "hard"
                elif e.key == pygame.K_t:
                    THEME_SYNTH = not THEME_SYNTH
                elif e.key == pygame.K_g:
                    SHOW_GRID = not SHOW_GRID
                elif e.key == pygame.K_v:
                    SHOW_SCANLINES = not SHOW_SCANLINES
                elif e.key == pygame.K_n:
                    SHOW_TRAILS = not SHOW_TRAILS
                elif e.key == pygame.K_m:
                    MUSIC_ENABLED = not MUSIC_ENABLED
                    if music_channel:
                        if MUSIC_ENABLED:
                            music_resume()
                        else:
                            music_fadeout(350)
                elif e.key == pygame.K_MINUS:
                    MUSIC_VOL = max(0.0, MUSIC_VOL - 0.05)
                    if music_channel: music_channel.set_volume(MUSIC_VOL)
                elif e.key == pygame.K_EQUALS:
                    MUSIC_VOL = min(1.0, MUSIC_VOL + 0.05)
                    if music_channel: music_channel.set_volume(MUSIC_VOL)

        keys = pygame.key.get_pressed()

        # ---------------- Logic by state ----------------
        if state == "TITLE":
            pass

        elif state == "COUNTDOWN":
            countdown_time -= dt
            if countdown_time <= 0:
                start_game_now()

        elif state == "PLAY":
            if not paused:
                p1_trail.append(p1.copy())
                p2_trail.append(p2.copy())

                # Left paddle (player)
                if keys[pygame.K_w]:
                    p1.y -= int(PADDLE_SPEED * dt)
                if keys[pygame.K_s]:
                    p1.y += int(PADDLE_SPEED * dt)
                p1.y = max(0, min(WIN_H - p1.height, p1.y))

                # Right paddle (AI or player)
                if ai_enabled:
                    preset = AI_PRESETS.get(ai_mode, AI_PRESETS["medium"])
                    ai_timer += dt
                    if ball_v.x <= 0:
                        target = WIN_H / 2
                    else:
                        if ai_timer >= preset["reaction"]:
                            ai_timer = 0.0
                            predicted = predict_ball_y(
                                (ball.x, ball.y), (ball_v.x, ball_v.y),
                                target_x=p2.left - ball_r, top=0, bottom=WIN_H, radius=ball_r
                            )
                            target = WIN_H / 2 if predicted is None else predicted + random.uniform(-preset["error"], preset["error"])
                        else:
                            target = ai_target_y
                    ai_target_y = target
                    max_dy = PADDLE_SPEED * preset["speed_mult"] * dt
                    dy = ai_target_y - p2.centery
                    if abs(dy) > max_dy:
                        dy = max_dy if dy > 0 else -max_dy
                    p2.y += int(dy)
                else:
                    if keys[pygame.K_UP]:
                        p2.y -= int(PADDLE_SPEED * dt)
                    if keys[pygame.K_DOWN]:
                        p2.y += int(PADDLE_SPEED * dt)
                p2.y = max(0, min(WIN_H - p2.height, p2.y))

                # Ball physics
                ball += ball_v * dt
                if ball.y - ball_r <= 0:
                    ball.y = ball_r; ball_v.y *= -1
                elif ball.y + ball_r >= WIN_H:
                    ball.y = WIN_H - ball_r; ball_v.y *= -1

                # Paddle collisions
                if (ball.x - ball_r <= p1.right and p1.top <= ball.y <= p1.bottom and ball_v.x < 0):
                    ball.x = p1.right + ball_r
                    ball_v.x *= -1.03
                    offset = ((ball.y - (p1.centery)) / (p1.height / 2))
                    ball_v.y += offset * 140

                if (ball.x + ball_r >= p2.left and p2.top <= ball.y <= p2.bottom and ball_v.x > 0):
                    ball.x = p2.left - ball_r
                    ball_v.x *= -1.03
                    offset = ((ball.y - (p2.centery)) / (p2.height / 2))
                    ball_v.y += offset * 140

                # Scoring
                if ball.x < -ball_r * 2:
                    score2 += 1
                    start_countdown()
                    countdown_time = 1.3
                elif ball.x > WIN_W + ball_r * 2:
                    score1 += 1
                    start_countdown()
                    countdown_time = 1.3

        # ---------------- RENDER ----------------
        scene = pygame.Surface((WIN_W, WIN_H)).convert()
        if THEME_SYNTH:
            draw_synth_background(scene, t, show_grid=SHOW_GRID)
        else:
            scene.fill(BG_COLOR)
            draw_center_dashes(scene, color=DASH_COLOR, dash_len=14, gap=10, width=4)

        # Paddles on scene (refracted by lens)
        if state == "TITLE":
            faint1 = tuple(min(255, int(c * 0.35)) for c in PADDLE1_COLOR)
            faint2 = tuple(min(255, int(c * 0.35)) for c in PADDLE2_COLOR)
            pygame.draw.rect(scene, faint1, p1)
            pygame.draw.rect(scene, faint2, p2)
        else:
            pygame.draw.rect(scene, PADDLE1_COLOR, p1)
            pygame.draw.rect(scene, PADDLE2_COLOR, p2)

        # Scores
        s1_col = (240, 245, 255) if not THEME_SYNTH else NEON_BLUE
        s2_col = (240, 245, 255) if not THEME_SYNTH else NEON_MAGENTA
        s1_surf = font_big.render(str(score1), True, s1_col)
        s2_surf = font_big.render(str(score2), True, s2_col)
        scene.blit(s1_surf, (WIN_W * 0.25 - s1_surf.get_width() / 2, 25))
        scene.blit(s2_surf, (WIN_W * 0.75 - s2_surf.get_width() / 2, 25))

        # Present scene
        screen.blit(scene, (0, 0))

        # Lens refraction
        ball_for_lens = (int(ball.x), int(ball.y)) if state != "TITLE" else (WIN_W // 2, WIN_H // 2)
        lens_warp_blit(scene, screen, center=ball_for_lens, radius=LENS_RADIUS, strength=LENS_STRENGTH, t=t)

        # Neon glows
        if THEME_SYNTH:
            if SHOW_TRAILS and state == "PLAY":
                for idx, rect in enumerate(reversed(p1_trail)):
                    a = int(18 * (idx / max(1, len(p1_trail))) ** 2)
                    if a > 0: draw_neon_rect_glow(screen, rect, PADDLE1_COLOR, strength=a, passes=1)
                for idx, rect in enumerate(reversed(p2_trail)):
                    a = int(18 * (idx / max(1, len(p2_trail))) ** 2)
                    if a > 0: draw_neon_rect_glow(screen, rect, PADDLE2_COLOR, strength=a, passes=1)
            draw_neon_rect_glow(screen, p1, PADDLE1_COLOR, strength=120, passes=3)
            draw_neon_rect_glow(screen, p2, PADDLE2_COLOR, strength=120, passes=3)

        # Ball visuals
        if state == "TITLE":
            bx, by = ball_for_lens
            pygame.draw.circle(screen, FG_COLOR, (bx, by), max(1, ball_r // 2))
            draw_ball_glow(screen, (bx, by), ball_r, color=(255, 110, 220), alpha=52)
            draw_translucent_ball(screen, (bx, by), ball_r, color=(245, 250, 255, 110))
        else:
            pygame.draw.circle(screen, FG_COLOR, (int(ball.x), int(ball.y)), max(1, ball_r // 2))
            draw_ball_glow(screen, (int(ball.x), int(ball.y)), ball_r, color=(255, 110, 220), alpha=48)
            draw_translucent_ball(screen, (int(ball.x), int(ball.y)), ball_r, color=(245, 250, 255, 110))

        # Overlays
        if state == "TITLE":
            title = "LIQUID GLASS PONG"
            sub   = "Press ENTER to Start"
            opts1 = "A: Toggle AI   1/2/3: Difficulty   Esc: Quit"
            opts2 = "T: Theme  G: Grid  V: Scanlines  N: Trails  M: Music  -/=: Vol"
            wob = math.sin(t * 1.2) * 3
            neon_text(screen, title, (WIN_W//2 - 360, WIN_H//2 - 110 + int(wob)), NEON_MAGENTA, glow_color=NEON_PURPLE, font=font_title)
            pulse = (math.sin(t * 3.0) * 0.5 + 0.5)
            col = (int(180 + 60 * pulse), int(255 * pulse), 255)
            neon_text(screen, sub, (WIN_W//2 - 170, WIN_H//2 + 0), col, glow_color=NEON_CYAN, font=font_sub)
            neon_text(screen, opts1, (WIN_W//2 - 300, WIN_H//2 + 50), NEON_CYAN, glow_color=NEON_PURPLE, font=font_small)
            neon_text(screen, opts2, (WIN_W//2 - 330, WIN_H//2 + 78), NEON_CYAN, glow_color=NEON_PURPLE, font=font_small)

        if state == "COUNTDOWN":
            n = max(0, int(math.ceil(countdown_time)))
            txt = str(max(1, min(3, n))) if countdown_time > 0 else "GO"
            size = 120 if txt != "GO" else 96
            f = pygame.font.SysFont(None, size)
            scale_wob = 1.0 + 0.05 * math.sin((3.2 - countdown_time) * 10.0)
            img = f.render(txt, True, NEON_MAGENTA if txt != "GO" else NEON_CYAN)
            img = pygame.transform.rotozoom(img, 0, scale_wob)
            pos = (WIN_W//2 - img.get_width()//2, WIN_H//2 - img.get_height()//2)
            for r, a in [(14, 90), (7, 140)]:
                off = pygame.Surface(img.get_size(), pygame.SRCALPHA)
                off.blit(img, (0,0)); off.set_alpha(a)
                screen.blit(off, (pos[0]-r, pos[1]-r), special_flags=pygame.BLEND_RGBA_ADD)
                screen.blit(off, (pos[0]+r, pos[1]+r), special_flags=pygame.BLEND_RGBA_ADD)
            screen.blit(img, pos)

        # HUD (bottom)
        label = f"AI: {'ON' if ai_enabled else 'OFF'} {ai_mode.title() if ai_enabled else ''}  |  Theme: {'Synthwave' if THEME_SYNTH else 'Classic'}"
        hud = font_small.render(label, True, (190, 200, 210))
        screen.blit(hud, (12, WIN_H - 28))
        if not HAS_NUMPY:
            warn = font_small.render("NumPy not found: glass + music simplified (install 'numpy' for best effect)", True, (180, 170, 170))
            screen.blit(warn, (12, WIN_H - 52))

        if SHOW_SCANLINES and THEME_SYNTH:
            draw_scanlines_overlay(screen, alpha=22, spacing=2)

        pygame.display.flip()

    pygame.quit()


if __name__ == "__main__":
    main()
