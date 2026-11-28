"""How the characters sound. No GTK in here, so it can be tested anywhere.

By default a character "speaks" in blips: one short note per letter at its own pitch, the
way game creatures do. It reads as a voice without being words, so it suits a pet that
rarely talks. With read-aloud on (for a child who cannot read the bubbles yet) the line is
spoken with espeak-ng instead, if that is installed.
"""
from __future__ import annotations

import io
import math
import os
import queue
import shutil
import struct
import subprocess
import tempfile
import threading
import wave

RATE = 22050
MAX_SECONDS = 3.5
VOWELS = set("aeiouAEIOU")
DEFAULT_VOICE = {"pitch": 520, "wave": "triangle"}


def _wave(shape, phase):
    """One sample of a waveform at `phase` (in cycles)."""
    frac = phase % 1.0
    if shape == "sine":
        return math.sin(2 * math.pi * frac)
    if shape == "square":
        return 0.6 if frac < 0.5 else -0.6
    return 4 * abs(frac - 0.5) - 1  # triangle: soft and a little reedy


def _note(samples, freq, seconds, shape, volume=0.28, slide=0.0):
    """Append one note with a quick attack and a fade, optionally sliding in pitch."""
    count = int(RATE * seconds)
    phase = 0.0
    for i in range(count):
        t = i / count
        envelope = min(1.0, t * 12) * (1 - t) ** 1.5
        phase += freq * (1 + slide * t) / RATE
        samples.append(volume * envelope * _wave(shape, phase))


def _wav(samples) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1.0, min(1.0, s)) * 32767)) for s in samples))
    return out.getvalue()


def blips(text: str, voice=None) -> bytes:
    """A line as creature-speak: a WAV with one blip per letter."""
    voice = dict(DEFAULT_VOICE, **(voice or {}))
    samples = []
    for ch in text:
        if len(samples) > RATE * MAX_SECONDS:
            break
        if not ch.isalnum():
            samples.extend([0.0] * int(RATE * (0.11 if ch in ".!?," else 0.05)))  # a breath
            continue
        step = (ord(ch.lower()) * 7) % 9 - 4            # each letter has its own note
        freq = voice["pitch"] * 2 ** ((step + (3 if ch in VOWELS else 0)) / 12)
        _note(samples, freq, 0.062, voice["wave"])
        samples.extend([0.0] * int(RATE * 0.012))
    if text.rstrip().endswith("?") and samples:        # a question lifts at the end
        _note(samples, voice["pitch"] * 1.5, 0.09, voice["wave"], slide=0.25)
    return _wav(samples)


def effect(name: str, voice=None) -> bytes:
    """A little noise for something that happened to it."""
    voice = dict(DEFAULT_VOICE, **(voice or {}))
    pitch, shape, samples = voice["pitch"], voice["wave"], []
    if name == "pet":        # a pleased two-note chirp
        _note(samples, pitch * 1.2, 0.09, shape)
        _note(samples, pitch * 1.6, 0.14, shape)
    elif name == "thrown":   # a yelp that falls away
        _note(samples, pitch * 2.0, 0.32, shape, slide=-0.55)
    elif name == "eat":      # munch munch munch
        for _ in range(3):
            _note(samples, pitch * 0.5, 0.05, "square", volume=0.18)
            samples.extend([0.0] * int(RATE * 0.07))
    elif name == "notice":   # "!"
        _note(samples, pitch * 1.8, 0.07, shape)
    elif name == "bounce":   # a rubber ball on a floor
        _note(samples, 190, 0.07, "sine", volume=0.34, slide=-0.45)
    elif name == "hop":
        _note(samples, pitch * 1.1, 0.12, shape, slide=0.6)
    else:
        raise ValueError(f"no sound called {name!r}")
    return _wav(samples)


def speech(text: str, voice=None):
    """The line read aloud by espeak-ng as a WAV, or None if that is not installed."""
    if not shutil.which("espeak-ng"):
        return None
    voice = dict(DEFAULT_VOICE, **(voice or {}))
    pitch = max(0, min(99, int((voice["pitch"] - 200) / 6)))  # 200-800 Hz onto espeak's 0-99
    try:
        done = subprocess.run(["espeak-ng", "-v", "en", "-p", str(pitch), "-s", "150", "--stdout", text],
                              capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 and done.stdout[:4] == b"RIFF" else None


def find_player():
    for candidate in (["pw-play"], ["paplay"], ["aplay", "-q"]):
        if shutil.which(candidate[0]):
            return candidate
    return None


class Speaker:
    """Plays sounds on a background thread, so the screen never waits for audio. If the
    machine has no way to play sound, everything here quietly does nothing."""

    def __init__(self, player=find_player, play=None):
        self.enabled = True
        self.read_aloud = False
        self._play = play or self._run_player
        self._player = player() if callable(player) else player
        self._queue = queue.Queue(maxsize=3)
        threading.Thread(target=self._work, daemon=True).start()

    def say(self, text, voice=None):
        if self.enabled:
            self._put(lambda: (self.read_aloud and speech(text, voice)) or blips(text, voice))

    def sound(self, name, voice=None):
        if self.enabled:
            self._put(lambda: effect(name, voice))

    def _put(self, make):
        try:
            self._queue.put_nowait(make)  # if three are waiting, this one is dropped
        except queue.Full:
            pass

    def _work(self):
        while True:
            make = self._queue.get()
            try:
                self._play(make())
            except Exception:
                pass  # sound is never worth a crash

    def _run_player(self, data: bytes):
        if not self._player:
            return
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(data)
        try:
            subprocess.run([*self._player, f.name], capture_output=True, timeout=15)
        finally:
            os.unlink(f.name)
