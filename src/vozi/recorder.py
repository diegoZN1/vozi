"""Grabación con pw-record (PipeWire): el micrófono solo se abre mientras grabas."""

from __future__ import annotations

import json
import logging
import os
import signal
import subprocess
import threading

import numpy as np

from .audio import SAMPLE_RATE

log = logging.getLogger(__name__)

SKIP_BYTES = SAMPLE_RATE // 100 * 2  # 10 ms: algunos micrófonos USB dan un chasquido al abrirse
_PROPS = '{ application.name = "Vozi" node.name = "vozi" media.role = "Communication" }'


class AudioBuffer:
    """Búfer PCM s16le seguro para lecturas concurrentes desde el hilo de streaming."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buf = bytearray()

    def append(self, chunk: bytes) -> None:
        with self._lock:
            self._buf += chunk

    def slice_bytes(self, byte_offset: int = 0) -> bytes:
        with self._lock:
            return bytes(self._buf[byte_offset:])

    def read_all(self) -> bytes:
        with self._lock:
            return bytes(self._buf)

    def __len__(self) -> int:
        with self._lock:
            return len(self._buf)


class Recorder:
    def __init__(self, device: str = ""):
        self.device = device
        self._proc: subprocess.Popen | None = None
        self._reader: threading.Thread | None = None
        self._buf = AudioBuffer()

    @property
    def recording(self) -> bool:
        return self._proc is not None

    @property
    def buffer(self) -> AudioBuffer:
        """Búfer de la grabación actual; cada grabación usa uno nuevo."""
        return self._buf

    def start(self) -> None:
        if self._proc:
            return
        cmd = ["pw-record", "--raw", "--rate", str(SAMPLE_RATE), "--channels", "1", "--format", "s16",
               "--latency", "30ms", "-P", _PROPS]
        if self.device:
            cmd += ["--target", self.device]
        cmd.append("-")
        buf = AudioBuffer()
        self._buf = buf
        self._proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self._reader = threading.Thread(target=self._read, args=(self._proc, buf), daemon=True)
        self._reader.start()

    def _read(self, proc: subprocess.Popen, buf: AudioBuffer) -> None:
        fd, skip = proc.stdout.fileno(), SKIP_BYTES
        while True:
            try:
                chunk = os.read(fd, 65536)
            except OSError as e:
                log.debug("Lectura de pw-record terminada: %s", e)
                break
            if not chunk:
                break
            if skip:
                chunk, skip = chunk[skip:], max(0, skip - len(chunk))
            if chunk:
                buf.append(chunk)

    def stop(self) -> np.ndarray:
        """Detiene la grabación y devuelve el audio como float32 a 16 kHz mono."""
        proc, self._proc = self._proc, None
        buf = self._buf
        if proc is None:
            return np.zeros(0, dtype=np.float32)
        proc.send_signal(signal.SIGINT)
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        if self._reader:
            self._reader.join(timeout=2)
        err = proc.stderr.read().decode(errors="replace").strip()
        proc.stderr.close()
        proc.stdout.close()

        data = buf.read_all()
        self._buf = AudioBuffer()
        if not data and err:
            raise RuntimeError(f"pw-record falló: {err}")
        return to_float(data)

    def cancel(self) -> None:
        self.stop()


def to_float(data: bytes) -> np.ndarray:
    """PCM s16le de pw-record a float32 en [-1, 1]."""
    if data[:4] == b"RIFF":  # por si alguna versión escribe cabecera WAV
        data = data[44:]
    data = data[: len(data) // 2 * 2]
    return np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768.0


def list_sources() -> list[dict]:
    """Micrófonos de PipeWire: [{'id', 'name', 'description', 'default'}]."""
    out = subprocess.run(["pw-dump"], capture_output=True, text=True, check=True).stdout
    objects = json.loads(out)
    default = ""
    for obj in objects:
        if obj.get("type") == "PipeWire:Interface:Metadata" and obj.get("props", {}).get("metadata.name") == "default":
            for item in obj.get("metadata", []):
                if item.get("key") == "default.audio.source":
                    value = item.get("value")
                    if isinstance(value, str):
                        try:
                            value = json.loads(value)
                        except json.JSONDecodeError:
                            value = {}
                    default = value.get("name", "") if isinstance(value, dict) else ""
    sources = []
    for obj in objects:
        props = obj.get("info", {}).get("props", {})
        if obj.get("type") == "PipeWire:Interface:Node" and props.get("media.class") == "Audio/Source":
            name = props.get("node.name", "")
            sources.append({
                "id": obj["id"],
                "name": name,
                "description": props.get("node.description") or props.get("node.nick") or name,
                "default": name == default,
            })
    return sources
