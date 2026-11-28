"""Procedural 100.0 BPM soundtrack + dry shell/voice.py Fox stems + desktop foley.

Everything is sample-accurate at 48,000 Hz stereo so visual impacts at 60 fps
(1 beat = 0.600s = 36 frames = 28,800 samples) lock within +/- 0 samples.
"""
from __future__ import annotations

import io
import math
import sys
import wave
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from shell import voice  # noqa: E402

SR = 48000
BPM = 100.0
BEAT = 60.0 / BPM          # 0.600 s exactly
FOX_VOICE = {"pitch": 620, "wave": "triangle"}


def write_wav(path: Path, stereo: np.ndarray):
    path.parent.mkdir(parents=True, exist_ok=True)
    peak = float(np.max(np.abs(stereo))) if stereo.size else 1.0
    if peak > 0.96:
        stereo = stereo * (0.96 / peak)
    pcm = np.clip(stereo * 32767.0, -32768, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def wav_bytes_to_48k_mono(data: bytes) -> np.ndarray:
    with wave.open(io.BytesIO(data), "rb") as w:
        src_sr = w.getframerate()
        raw = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float64) / 32768.0
    if src_sr == SR or raw.size == 0:
        return raw
    n_out = int(round(raw.size * SR / src_sr))
    x_old = np.linspace(0.0, 1.0, raw.size, endpoint=False)
    x_new = np.linspace(0.0, 1.0, n_out, endpoint=False)
    mono = np.interp(x_new, x_old, raw)
    # Gentle warm one-pole low-pass (~7 kHz) so triangle waves feel cozy, never buzzy
    a = 0.58
    out = np.empty_like(mono)
    y = 0.0
    for i, x in enumerate(mono):
        y = y + a * (x - y)
        out[i] = y
    return out


def fox_sfx(name: str, gain: float = 0.85) -> np.ndarray:
    return wav_bytes_to_48k_mono(voice.effect(name, FOX_VOICE)) * gain


def fox_blips(text: str, gain: float = 0.75) -> np.ndarray:
    return wav_bytes_to_48k_mono(voice.blips(text, FOX_VOICE)) * gain


# ---- Tactile Desktop Foley --------------------------------------------------

def foley_key(seed: int = 0, pitch: float = 1.0, gain: float = 0.35) -> np.ndarray:
    """Soft mechanical laptop key tick."""
    rng = np.random.default_rng(seed)
    n = int(SR * 0.045)
    t = np.arange(n) / SR
    click = np.sin(2 * np.pi * (1450 * pitch) * t) * np.exp(-t * 150) * 0.45
    thock = np.sin(2 * np.pi * (240 * pitch) * t) * np.exp(-t * 85) * 0.55
    noise = rng.normal(0, 1, n) * np.exp(-t * 220) * 0.25
    return (click + thock + noise) * gain


def foley_typing_burst(count: int, span_s: float, seed: int = 1, pitch: float = 1.0, gain: float = 0.32) -> np.ndarray:
    rng = np.random.default_rng(seed)
    buf = np.zeros(int(SR * (span_s + 0.1)))
    for i in range(count):
        at = int(SR * (i / max(1, count) * span_s + rng.uniform(-0.012, 0.012)))
        at = max(0, min(buf.size - 1, at))
        k = foley_key(seed * 100 + i, pitch=pitch * rng.uniform(0.92, 1.08), gain=gain)
        end = min(buf.size, at + k.size)
        buf[at:end] += k[:end - at]
    return buf


def foley_slide(dur: float = 0.35, gain: float = 0.28) -> np.ndarray:
    """Soft papery window-slide whoosh."""
    rng = np.random.default_rng(7)
    n = int(SR * dur)
    t = np.arange(n) / SR
    env = np.sin(np.pi * t / dur) ** 1.6
    white = rng.normal(0, 1, n)
    # Band-pass feel via two-stage smoothing difference
    y1 = np.convolve(white, np.ones(18) / 18, mode="same")
    y2 = np.convolve(white, np.ones(65) / 65, mode="same")
    return (y1 - y2) * env * gain * 2.2


def foley_slam(gain: float = 0.85) -> np.ndarray:
    """Punchy comedic tab-close thump + crisp snap."""
    rng = np.random.default_rng(99)
    n = int(SR * 0.22)
    t = np.arange(n) / SR
    sub = np.sin(2 * np.pi * (150 * np.exp(-t * 14) + 46) * t) * np.exp(-t * 18) * 0.85
    snap = rng.normal(0, 1, n) * np.exp(-t * 120) * 0.45
    return (sub + snap) * gain


def foley_chime(freq: float = 880.0, gain: float = 0.30) -> np.ndarray:
    """Warm glassy confirmation chime."""
    n = int(SR * 0.55)
    t = np.arange(n) / SR
    env = np.minimum(1.0, t * 180) * np.exp(-t * 6.5)
    sig = 0.7 * np.sin(2 * np.pi * freq * t) + 0.3 * np.sin(2 * np.pi * freq * 1.5 * t)
    return sig * env * gain


def foley_crackle(dur: float = 3.0, gain: float = 0.24) -> np.ndarray:
    """Cozy hearth ember crackle."""
    rng = np.random.default_rng(42)
    n = int(SR * dur)
    t = np.arange(n) / SR
    rumble = np.convolve(rng.normal(0, 1, n), np.ones(160) / 160, mode="same") * 0.45
    pops = np.zeros(n)
    for _ in range(int(dur * 16)):
        at = int(rng.integers(0, max(1, n - 400)))
        pn = min(300, n - at)
        pt = np.arange(pn) / SR
        pops[at:at + pn] += rng.normal(0, 1, pn) * np.exp(-pt * 140) * rng.uniform(0.3, 0.9)
    env = np.minimum(1.0, t * 4) * np.minimum(1.0, (dur - t) * 4)
    return (rumble + pops) * env * gain


# ---- Warm 100.0 BPM Musical Bed (Rhodes + Plucked Bass + Lo-fi Kit) ---------

def _midi_hz(m: float) -> float:
    return 440.0 * (2.0 ** ((m - 69.0) / 12.0))


def _rhodes_note(midi: float, dur: float, vel: float = 0.14) -> np.ndarray:
    n = int(SR * dur)
    t = np.arange(n) / SR
    f = _midi_hz(midi)
    env = np.minimum(1.0, t * 90.0) * np.exp(-t * 1.35)
    tine = np.sin(2 * np.pi * f * 3.0 * t) * np.exp(-t * 18.0) * 0.16
    body = np.sin(2 * np.pi * f * t) + 0.22 * np.sin(2 * np.pi * f * 2.0 * t) * np.exp(-t * 4.0)
    trem = 1.0 + 0.08 * np.sin(2 * np.pi * 4.2 * t)
    return (body + tine) * env * trem * vel


def _bass_note(midi: float, dur: float, vel: float = 0.34) -> np.ndarray:
    n = int(SR * dur)
    t = np.arange(n) / SR
    f = _midi_hz(midi)
    env = np.minimum(1.0, t * 140.0) * np.exp(-t * 3.8)
    sig = np.sin(2 * np.pi * f * t) + 0.32 * np.sin(2 * np.pi * f * 2.0 * t) * np.exp(-t * 9.0)
    return sig * env * vel


def _kick(vel: float = 0.48) -> np.ndarray:
    n = int(SR * 0.20)
    t = np.arange(n) / SR
    phase = 2 * np.pi * (52.0 * t + (110.0 / 28.0) * (1.0 - np.exp(-28.0 * t)))
    return np.sin(phase) * np.exp(-t * 15.0) * vel


def _snare(vel: float = 0.26, seed: int = 3) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(SR * 0.16)
    t = np.arange(n) / SR
    tone = np.sin(2 * np.pi * 195.0 * t) * np.exp(-t * 35.0) * 0.45
    noise = rng.normal(0, 1, n)
    brush = noise - np.convolve(noise, np.ones(12) / 12, mode="same")
    return (tone + brush * np.exp(-t * 24.0) * 0.75) * vel


def _hat(vel: float = 0.08, open_h: bool = False, seed: int = 5) -> np.ndarray:
    rng = np.random.default_rng(seed)
    dur = 0.14 if open_h else 0.045
    n = int(SR * dur)
    t = np.arange(n) / SR
    noise = rng.normal(0, 1, n)
    hp = noise - np.convolve(noise, np.ones(5) / 5, mode="same")
    return hp * np.exp(-t * (22.0 if open_h else 85.0)) * vel


def add_mono(buf: np.ndarray, sig: np.ndarray, t_sec: float, pan: float = 0.0):
    """Mix mono `sig` into stereo `buf` (N, 2) at `t_sec` with pan in [-1, 1]."""
    i0 = int(round(t_sec * SR))
    if i0 >= buf.shape[0] or sig.size == 0:
        return
    if i0 < 0:
        sig = sig[-i0:]
        i0 = 0
    n = min(sig.size, buf.shape[0] - i0)
    if n <= 0:
        return
    l_gain = math.cos((pan + 1.0) * math.pi / 4.0)
    r_gain = math.sin((pan + 1.0) * math.pi / 4.0)
    buf[i0:i0 + n, 0] += sig[:n] * l_gain
    buf[i0:i0 + n, 1] += sig[:n] * r_gain


def render_groove(total_beats: int, mode: str = "full") -> np.ndarray:
    """Render a warm 100.0 BPM stereo bed for either 'proof' (12 beats) or 'full' (100 beats)."""
    total_s = total_beats * BEAT + 0.5
    buf = np.zeros((int(SR * total_s), 2), dtype=np.float64)
    # Cozy Fmaj9 -> Em7 -> Dm9 -> Cmaj9 progression (4 beats per chord)
    chords = [
        (41, [53, 57, 60, 64, 67]),   # Fmaj9
        (40, [52, 55, 59, 62, 67]),   # Em7
        (38, [50, 53, 57, 60, 64]),   # Dm9
        (36, [48, 52, 55, 59, 62]),   # Cmaj9
    ]
    kick_wav = _kick(0.46)
    snare_wav = _snare(0.24)
    hat_c = _hat(0.065, False)
    hat_o = _hat(0.085, True)

    for b in range(total_beats):
        t = b * BEAT
        bar = b // 4
        beat_in_bar = b % 4
        root, notes = chords[bar % len(chords)]

        if mode == "proof":
            drums_on = True
            rhodes_on = True
            bass_on = True
            # Brief half-beat tension drop right before Shot 20 slam (beat 9)
            if b == 9:
                drums_on = False
        else:
            # 100-beat full trailer arrangement:
            # b 0..2: sparse sub kick stabs (Hook sky stabs)
            # b 3..11: groove enters on premise cards
            # b 12..51: full warm groove (Body + Hands)
            # b 52..54: break / tension drop for Cats distraction + sideeye!
            # b 55..71: groove punches back in (Tab slam + Fox browser + Fireplace)
            # b 72..81: stripped warm Rhodes night-shift pad (no drums!)
            # b 82..91: sunrise swell + soft kick pulse
            # b 92..99: gentle resolve fade on end card
            drums_on = (3 <= b <= 51) or (55 <= b <= 71)
            rhodes_on = (b >= 3)
            bass_on = (0 <= b <= 51) or (55 <= b <= 71) or (82 <= b <= 93)

        # Bass
        if bass_on:
            if b < 3 and mode == "full":
                add_mono(buf, _bass_note(root, 0.45, 0.36), t, 0.0)
            elif beat_in_bar == 0:
                add_mono(buf, _bass_note(root, 1.05, 0.32), t, -0.05)
            elif beat_in_bar == 2:
                add_mono(buf, _bass_note(root + 7, 0.55, 0.25), t, -0.05)
                add_mono(buf, _bass_note(root + 5, 0.45, 0.20), t + BEAT * 0.5, -0.05)

        # Rhodes chords
        if rhodes_on and beat_in_bar == 0:
            vel = 0.095 if (72 <= b <= 81 and mode == "full") else 0.085
            if mode == "full" and b >= 92:
                vel *= max(0.25, 1.0 - (b - 92) / 9.0)
            dur = BEAT * (3.8 if (72 <= b <= 81) else 3.4)
            for idx, m in enumerate(notes):
                pan = -0.35 + 0.70 * (idx / max(1, len(notes) - 1))
                add_mono(buf, _rhodes_note(m + (12 if 82 <= b <= 91 and idx >= 3 else 0), dur, vel), t + idx * 0.014, pan)
        elif rhodes_on and beat_in_bar == 2 and drums_on:
            # Syncopated warm comp stab
            for idx, m in enumerate(notes[1:4]):
                add_mono(buf, _rhodes_note(m, 0.48, 0.05), t + BEAT * 0.5 + idx * 0.01, 0.2)

        # Drums
        if drums_on:
            if beat_in_bar in (0, 2):
                add_mono(buf, kick_wav, t, 0.0)
            if beat_in_bar == 2 and (bar % 2 == 1):
                add_mono(buf, _kick(0.30), t + BEAT * 0.75, 0.0)
            if beat_in_bar in (1, 3):
                add_mono(buf, snare_wav, t, 0.06)
            add_mono(buf, hat_c, t, -0.18)
            add_mono(buf, hat_o if beat_in_bar == 3 else hat_c, t + BEAT * 0.52, -0.15)
        elif mode == "full" and b < 3:
            add_mono(buf, _kick(0.42), t, 0.0)
        elif mode == "full" and 82 <= b <= 91 and beat_in_bar == 0:
            add_mono(buf, _kick(0.24), t, 0.0)

    # Smooth tail fade-out on final 1.2s
    fade_n = int(SR * 1.2)
    end_idx = int(total_beats * BEAT * SR)
    buf = buf[:end_idx]
    if buf.shape[0] > fade_n:
        ramp = np.linspace(1.0, 0.0, fade_n)[:, None]
        buf[-fade_n:] *= ramp
    return buf


def build_proof_mix(out_wav: Path, events: list[tuple[float, str, float]]):
    """Build 7.20s (12-beat) stereo mix for the 4-shot proof cut."""
    buf = render_groove(12, mode="proof")
    for t_sec, kind, pan in events:
        if kind in ("hop", "bounce", "thrown", "notice", "pet", "eat"):
            add_mono(buf, fox_sfx(kind, 0.92), t_sec, pan)
        elif kind == "slam":
            add_mono(buf, foley_slam(0.95), t_sec, pan)
        elif kind == "slide":
            add_mono(buf, foley_slide(0.32, 0.35), t_sec, pan)
    write_wav(out_wav, buf)
    return out_wav
