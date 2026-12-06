"""Motor de transcripción híbrido: Parakeet TDT (ONNX Runtime) y faster-whisper.

Antes de transcribir, el audio pasa por un preprocesado ligero (filtro pasa-altos
y normalización de ganancia) para evitar que el VAD descarte dictados suaves. Si el VAD
aun así no encuentra voz en audio audible, se reintenta la transcripción completa.
"""

from __future__ import annotations

import gc
import itertools
import logging
import os
import re
import threading
import time
import zlib

import numpy as np

from .audio import SAMPLE_RATE, VAD_FALLBACK_DBFS, level_dbfs, preprocess

log = logging.getLogger(__name__)

MAX_FRAMES = 3000  # ventana nativa de Whisper: 30 s a 100 frames/s
PAD_FRAMES = 150  # 1.5 s de margen después de la voz
MIN_DYNAMIC_FRAMES = 600  # mínimo 6 s para evitar bucles de Whisper en clips muy cortos
MAX_CHUNK_S = 28.0

ONNX_ALIASES = {
    "parakeet-v3": "nemo-parakeet-tdt-0.6b-v3",
    "parakeet": "nemo-parakeet-tdt-0.6b-v3",
    "parakeet-v2": "nemo-parakeet-tdt-0.6b-v2",
    "canary-v2": "nemo-canary-1b-v2",
}
ONNX_PREFIXES = ("nemo-", "onnx-community/", "gigaam-", "t-tech/", "alphacep/")

_HALLUCINATIONS = re.compile(
    r"amara\.org|subt[ií]tulos (realizados )?por|subtitles by|gracias por ver|"
    r"thanks for watching|thank you for watching|suscr[ií]bete",
    re.IGNORECASE,
)


def is_onnx_model(model: str) -> bool:
    return model in ONNX_ALIASES or model.startswith(ONNX_PREFIXES)


def resolve_onnx_model(model: str) -> str:
    return ONNX_ALIASES.get(model, model)


def _onnx_quant(compute_type: str) -> str | None:
    return "int8" if compute_type == "int8" else None


def default_threads() -> int:
    # Con más hilos que la mitad de los lógicos el rendimiento empeora en CPUs híbridas
    # (núcleos P+E, hyperthreading) y más aún si el navegador está usando CPU.
    return max(2, (os.cpu_count() or 4) // 2)


def download_model(cfg) -> None:
    """Descarga el modelo configurado para tenerlo listo sin conexión."""
    if is_onnx_model(cfg.model):
        from onnx_asr.loader import create_asr_resolver

        model_id = resolve_onnx_model(cfg.model)
        create_asr_resolver(model_id, offline=False).resolve_model(quantization=_onnx_quant(cfg.compute_type))
    elif "/" not in cfg.model:
        from faster_whisper.utils import download_model as fw_download

        fw_download(cfg.model)


class Engine:
    def __init__(self, cfg):
        self.cfg = cfg
        self._backend: str = "onnx" if is_onnx_model(cfg.model) else "whisper"
        self._model = None
        self._tokenizers = {}
        self._lock = threading.Lock()
        self.last_used = time.monotonic()

    @property
    def loaded(self) -> bool:
        return self._model is not None

    def load(self) -> float:
        with self._lock:
            return self._load()

    def _load(self) -> float:
        if self._model is not None:
            return 0.0
        t = time.perf_counter()
        if self._backend == "onnx":
            self._load_onnx()
        else:
            self._load_whisper()
        trim_memory()
        self.last_used = time.monotonic()
        elapsed = time.perf_counter() - t
        log.info("Modelo %s (%s) cargado en %.2fs", self.cfg.model, self._backend, elapsed)
        return elapsed

    def _load_onnx(self) -> None:
        import onnxruntime as ort
        from onnx_asr.loader import Manager

        sess_opts = ort.SessionOptions()
        sess_opts.intra_op_num_threads = self.cfg.threads or default_threads()
        sess_opts.inter_op_num_threads = 1
        sess_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL

        manager = Manager(sess_options=sess_opts, providers=["CPUExecutionProvider"])
        model_id = resolve_onnx_model(self.cfg.model)
        quant = _onnx_quant(self.cfg.compute_type)
        try:
            self._model = manager.create_asr(model_id, quantization=quant, offline=True)
        except Exception:  # noqa: BLE001 — onnx-asr/hf lanzan distintos errores si falta en caché local
            log.info("Descargando el modelo %s (solo la primera vez)…", self.cfg.model)
            self._model = manager.create_asr(model_id, quantization=quant, offline=False)
        # Calentamiento de la sesión ONNX
        self._model.recognize(np.zeros(SAMPLE_RATE, dtype=np.float32), sample_rate=SAMPLE_RATE)

    def _load_whisper(self) -> None:
        from faster_whisper import WhisperModel

        opts = {
            "device": "cpu",
            "compute_type": self.cfg.compute_type,
            "cpu_threads": self.cfg.threads or default_threads(),
            "num_workers": 1,
        }
        try:  # sin consultar a Hugging Face en cada arranque
            self._model = WhisperModel(self.cfg.model, local_files_only=True, **opts)
        except Exception:  # noqa: BLE001 — fallback a descarga si no está en caché local
            log.info("Descargando el modelo %s (solo la primera vez)…", self.cfg.model)
            self._model = WhisperModel(self.cfg.model, **opts)
        self._tokenizers.clear()
        # La primera inferencia reserva memoria y es lenta: se hace aquí, no al dictar.
        self._decode(np.zeros(SAMPLE_RATE, dtype=np.float32), allow_fallback=False)

    def unload(self) -> None:
        with self._lock:
            if self._model is None:
                return
            self._unload_locked()

    def unload_if_idle(self, limit_s: float) -> bool:
        """Descarga el modelo de forma atómica solo si lleva más de `limit_s` sin usarse."""
        with self._lock:
            if self._model is None or (time.monotonic() - self.last_used) <= limit_s:
                return False
            self._unload_locked()
            return True

    def _unload_locked(self) -> None:
        self._model = None
        self._tokenizers.clear()
        gc.collect()
        trim_memory()
        log.info("Modelo descargado de memoria")

    def transcribe(self, audio: np.ndarray, context: str = "") -> str:
        """Transcribe el audio. `context` es el texto dictado justo antes, si lo hay."""
        if audio.size == 0:
            return ""
        raw_level = level_dbfs(audio)
        clean = preprocess(audio, SAMPLE_RATE)

        with self._lock:
            self._load()
            texts = []
            for chunk in self._speech_chunks(clean, raw_level=raw_level):
                if self._backend == "onnx":
                    res = self._model.recognize(chunk, sample_rate=SAMPLE_RATE)
                    t = res.strip() if isinstance(res, str) else str(res).strip()
                else:
                    t = self._decode(chunk, " ".join([context, *texts]))
                if t:
                    texts.append(t)
            self.last_used = time.monotonic()

        text = " ".join(texts).strip()
        if self._backend == "whisper" and _HALLUCINATIONS.search(text) and len(text) < 80:
            log.info("Descartada alucinación típica: %r", text)
            return ""
        return text

    def find_cut(self, audio: np.ndarray, min_s: float = 10.0) -> int:
        """Busca la última pausa del audio para transcribir hasta ahí mientras se sigue grabando.

        Solo corta entre dos tramos de voz (así la frase anterior está completa) y nunca
        en el último segundo. Devuelve el número de muestras a transcribir, o 0.
        """
        if not self.cfg.vad or len(audio) < min_s * SAMPLE_RATE:
            return 0
        from faster_whisper.vad import VadOptions, get_speech_timestamps

        clean = preprocess(audio, SAMPLE_RATE)
        stamps = get_speech_timestamps(clean, VadOptions(min_silence_duration_ms=500, speech_pad_ms=400))
        limit = len(clean) - SAMPLE_RATE
        cut = 0
        for prev, nxt in itertools.pairwise(stamps):
            mid = (prev["end"] + nxt["start"]) // 2
            if mid <= limit:
                cut = mid
        return cut if cut >= min_s * SAMPLE_RATE else 0

    # --- internos ---------------------------------------------------------

    def _speech_chunks(self, audio: np.ndarray, raw_level: float = -120.0) -> list[np.ndarray]:
        if self.cfg.vad:
            from faster_whisper.vad import VadOptions, collect_chunks, get_speech_timestamps

            stamps = get_speech_timestamps(
                audio,
                VadOptions(min_silence_duration_ms=500, max_speech_duration_s=MAX_CHUNK_S, speech_pad_ms=400),
            )
            if stamps:
                chunks, _ = collect_chunks(audio, stamps, max_duration=MAX_CHUNK_S)
            elif raw_level > VAD_FALLBACK_DBFS:
                log.info("VAD no detectó voz pese a nivel %.0f dBFS; reintentando sin VAD", raw_level)
                chunks = self._slice_chunks(audio)
            else:
                return []
        else:
            chunks = self._slice_chunks(audio)
        return [c for c in chunks if c.size >= SAMPLE_RATE // 10]

    @staticmethod
    def _slice_chunks(audio: np.ndarray) -> list[np.ndarray]:
        step = int(MAX_CHUNK_S * SAMPLE_RATE)
        return [audio[i : i + step] for i in range(0, len(audio), step)]

    def _tokenizer(self, language: str):
        tok = self._tokenizers.get(language)
        if tok is None:
            from faster_whisper.tokenizer import Tokenizer
            from faster_whisper.transcribe import get_suppressed_tokens

            m = self._model
            tok = Tokenizer(m.hf_tokenizer, m.model.is_multilingual, task="transcribe", language=language)
            prompt = self.cfg.initial_prompt.strip()
            tok.vozi_base = tok.encode(" " + prompt) if prompt else []
            tok.vozi_suppress = get_suppressed_tokens(tok, [-1])
            self._tokenizers[language] = tok
        return tok

    def _use_full_window(self) -> bool:
        return any(k in self.cfg.model for k in ("large-v3", "turbo"))

    def _decode(self, chunk: np.ndarray, context: str = "", allow_fallback: bool = True) -> str:
        feats = self._model.feature_extractor(chunk)
        n = min(feats.shape[1], MAX_FRAMES)
        if self._use_full_window():
            frames = MAX_FRAMES
        else:
            frames = min(MAX_FRAMES, max(MIN_DYNAMIC_FRAMES, n + PAD_FRAMES))
            frames += frames % 2

        text, ok = self._generate(feats, n, frames, self.cfg.beam_size, context)
        if not ok and allow_fallback and frames < MAX_FRAMES:
            log.info("Resultado dudoso (%r); reintentando con ventana completa", text[:60])
            text, ok = self._generate(feats, n, MAX_FRAMES, max(self.cfg.beam_size, 5), context)
        return text

    def _generate(self, feats: np.ndarray, n: int, frames: int, beam: int, context: str) -> tuple[str, bool]:
        import ctranslate2

        m = self._model
        x = np.zeros((1, feats.shape[0], frames), dtype=np.float32)
        x[0, :, :n] = feats[:, :n]
        enc = m.model.encode(ctranslate2.StorageView.from_array(x), to_cpu=False)

        language = self.cfg.language
        if not language:
            language = m.model.detect_language(enc)[0][0][0][2:-2]
        tok = self._tokenizer(language)
        previous = tok.vozi_base
        if context.strip():  # las últimas palabras ya dictadas dan continuidad a la puntuación
            previous = previous + tok.encode(" " + context.strip())[-96:]
        prompt = m.get_prompt(tok, previous, without_timestamps=True)

        r = m.model.generate(
            enc,
            [prompt],
            beam_size=beam,
            patience=1,
            length_penalty=1,
            max_length=m.max_length,
            return_scores=True,
            return_no_speech_prob=True,
            suppress_blank=True,
            suppress_tokens=tok.vozi_suppress,
        )[0]
        ids = [t for t in r.sequences_ids[0] if t < tok.eot]
        text = tok.decode(ids).strip()
        avg_logprob = r.scores[0] * len(ids) / (len(ids) + 1)

        if r.no_speech_prob > 0.6 and avg_logprob < -1.0:
            return "", True  # silencio o ruido: no hay nada que escribir
        repetitive = bool(text) and len(text) / len(zlib.compress(text.encode())) > 2.4
        return text, not repetitive and avg_logprob >= -1.0


def trim_memory() -> None:
    """Devuelve al sistema la memoria que glibc retiene tras una inferencia (~400 MB)."""
    try:
        import ctypes

        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):
        log.debug("malloc_trim no disponible")
