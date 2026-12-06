import time

import numpy as np

from vozi import engine
from vozi.config import Config


def test_model_aliases_and_detection():
    assert engine.is_onnx_model("parakeet-v3") is True
    assert engine.is_onnx_model("parakeet") is True
    assert engine.is_onnx_model("nemo-parakeet-tdt-0.6b-v3") is True
    assert engine.is_onnx_model("small") is False
    assert engine.is_onnx_model("large-v3-turbo") is False
    assert engine.resolve_onnx_model("parakeet-v3") == "nemo-parakeet-tdt-0.6b-v3"


def test_vad_fallback_on_audible_audio(monkeypatch):
    eng = engine.Engine(Config(model="parakeet-v3", vad=True))
    eng._model = object()  # evita carga real

    monkeypatch.setattr("faster_whisper.vad.get_speech_timestamps", lambda *a, **kw: [])
    t = np.arange(16000, dtype=np.float32) / 16000
    audible = 0.05 * np.sin(2 * np.pi * 300 * t)  # ~ -26 dBFS

    chunks = eng._speech_chunks(audible, raw_level=-26.0)
    assert len(chunks) == 1
    assert len(chunks[0]) == 16000

    # Audio verdaderamente silencioso sí se descarta
    assert eng._speech_chunks(audible * 0.01, raw_level=-66.0) == []


def test_hallucination_filter_and_onnx_transcribe():
    eng = engine.Engine(Config(model="parakeet-v3", vad=False))

    class FakeOnnx:
        def recognize(self, chunk, sample_rate=16000):
            return "Hola mundo."

    eng._model = FakeOnnx()
    t = np.arange(16000, dtype=np.float32) / 16000
    audio = 0.2 * np.sin(2 * np.pi * 300 * t)
    assert eng.transcribe(audio) == "Hola mundo."

    # Whisper descarta alucinación típica en texto corto
    eng_w = engine.Engine(Config(model="small", vad=False))
    eng_w._model = object()
    eng_w._decode = lambda chunk, ctx="": "¡Suscríbete!"
    assert eng_w.transcribe(audio) == ""


def test_unload_if_idle_respects_recent_usage():
    eng = engine.Engine(Config(model="small"))
    eng._model = object()
    eng.last_used = time.monotonic()
    assert eng.unload_if_idle(60.0) is False
    assert eng.loaded is True

    eng.last_used = time.monotonic() - 120.0
    assert eng.unload_if_idle(60.0) is True
    assert eng.loaded is False
