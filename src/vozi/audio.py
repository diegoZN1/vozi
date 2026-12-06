"""Preprocesado de audio en NumPy: medición de nivel, filtro pasa-altos y normalización."""

from __future__ import annotations

import numpy as np

SAMPLE_RATE = 16000
QUIET_DBFS = -32.0  # por debajo, el micrófono casi no captó nada (la voz suele estar entre -25 y -5)
VAD_FALLBACK_DBFS = -38.0  # si el VAD no detecta voz pero el nivel supera esto, se reintenta sin VAD


def level_dbfs(audio: np.ndarray) -> float:
    """Nivel de los sonidos más fuertes en dBFS (percentil 99, para ignorar chasquidos sueltos)."""
    if audio.size == 0:
        return -120.0
    p99 = float(np.percentile(np.abs(audio), 99))
    return float(20 * np.log10(max(p99, 1e-6)))


def highpass(audio: np.ndarray, sample_rate: int = SAMPLE_RATE, low_hz: float = 50.0, high_hz: float = 90.0) -> np.ndarray:
    """Elimina el offset DC y atenúa zumbidos graves (<80 Hz) sin desfase (FFT con coseno alzado)."""
    if audio.size < 32:
        return audio.astype(np.float32, copy=True)
    x = audio.astype(np.float32, copy=True) - float(np.mean(audio))
    spectrum = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(len(x), 1.0 / sample_rate)
    t = np.clip((freqs - low_hz) / (high_hz - low_hz), 0.0, 1.0)
    gain = 0.5 * (1.0 - np.cos(np.pi * t))
    return np.fft.irfft(spectrum * gain, n=len(x)).astype(np.float32)


def normalize(
    audio: np.ndarray,
    target_p99: float = 0.35,
    min_p99: float = 0.008,
    max_gain: float = 12.0,
) -> np.ndarray:
    """Normaliza la voz suave hacia ~-9 dBFS sin amplificar silencio puro ni producir clipping."""
    if audio.size == 0:
        return audio.astype(np.float32, copy=False)
    p99 = float(np.percentile(np.abs(audio), 99))
    if p99 <= min_p99 or p99 >= target_p99:
        return np.clip(audio, -1.0, 1.0).astype(np.float32, copy=False)
    peak = float(np.max(np.abs(audio)))
    gain = min(target_p99 / p99, max_gain, 0.95 / max(peak, 1e-6))
    return np.clip(audio * gain, -1.0, 1.0).astype(np.float32)


def preprocess(audio: np.ndarray, sample_rate: int = SAMPLE_RATE) -> np.ndarray:
    """Limpia y normaliza el audio antes de pasar por el VAD o el motor ASR."""
    if audio.size == 0:
        return np.zeros(0, dtype=np.float32)
    return normalize(highpass(audio, sample_rate))
