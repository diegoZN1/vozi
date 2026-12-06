"""Configuración en ~/.config/vozi/config.toml (todas las claves son opcionales)."""

from __future__ import annotations

import logging
import os
import tomllib
from dataclasses import dataclass, fields
from pathlib import Path

log = logging.getLogger(__name__)

CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "vozi"
CONFIG_FILE = CONFIG_DIR / "config.toml"

VALID_COMPUTE_TYPES = {"int8", "float32", "fp32", "float16", "int8_float16", "auto", ""}

DEFAULT_TOML = """\
# Configuración de Vozi. Tras editar: vozi restart

# Modelo: "parakeet-v3" (recomendado: Parakeet TDT 0.6B v3 INT8, rápido y muy preciso en español/inglés)
# o "small" (Whisper ligero, ~630 MB RAM). También: "base", "medium", "large-v3-turbo",
# o una ruta a un modelo CTranslate2 / ONNX.
model = "parakeet-v3"
compute_type = "int8"
# Hilos de CPU para la IA (0 = automático: la mitad de los hilos del procesador).
threads = 0

# Idioma del dictado para Whisper ("es", "en", ...). Vacío = detección automática.
language = "es"
# 1 = más rápido. 5 = un poco más preciso (solo Whisper).
beam_size = 1
# Texto de ejemplo para orientar jerga, nombres propios o puntuación (solo Whisper).
initial_prompt = ""
# Quita los silencios antes de transcribir (más rápido, evita alucinaciones).
vad = true

# Liberar la RAM del modelo tras N minutos sin uso (0 = nunca; recargarlo tarda ~1 s).
unload_after_min = 0

# Micrófono de PipeWire (nombre exacto de `vozi devices`). Vacío = el predeterminado del sistema.
input_device = ""
# Límite de seguridad de una grabación, en segundos.
max_seconds = 300

# Pegar automáticamente el texto en la ventana activa (requiere `vozi setup-paste`).
paste = false
# Combinación para pegar: "shift+insert" funciona en navegadores, editores y terminales.
# Alternativas: "ctrl+v", "ctrl+shift+v".
paste_keys = "shift+insert"
# Restaurar el contenido previo del portapapeles tras pegar automáticamente (opcional;
# útil en Sway/Hyprland/KDE; en GNOME `wl-paste` abre ventanas breves que roban foco).
restore_clipboard = false

# Sonidos (al empezar, al terminar y cuando el texto está listo) y notificaciones de escritorio.
sounds = true
# Estilo: "burbuja", "moderno" o "clasico". Escúchalos con: vozi sounds
sound_theme = "burbuja"
notifications = true
"""


@dataclass
class Config:
    model: str = "parakeet-v3"
    compute_type: str = "int8"
    threads: int = 0
    language: str = "es"
    beam_size: int = 1
    initial_prompt: str = ""
    vad: bool = True
    unload_after_min: int = 0
    input_device: str = ""
    max_seconds: int = 300
    paste: bool = False
    paste_keys: str = "shift+insert"
    restore_clipboard: bool = False
    sounds: bool = True
    sound_theme: str = "burbuja"
    notifications: bool = True


def validate(cfg: Config) -> None:
    """Valida los valores de configuración antes de guardarlos o aplicarlos."""
    from .output import parse_keys

    parse_keys(cfg.paste_keys)
    if cfg.beam_size < 1:
        raise ValueError("beam_size debe ser >= 1")
    if cfg.threads < 0:
        raise ValueError("threads debe ser >= 0")
    if cfg.max_seconds < 1:
        raise ValueError("max_seconds debe ser >= 1")
    if cfg.unload_after_min < 0:
        raise ValueError("unload_after_min debe ser >= 0")
    if cfg.compute_type not in VALID_COMPUTE_TYPES:
        opts = ", ".join(sorted(k for k in VALID_COMPUTE_TYPES if k))
        raise ValueError(f"compute_type inválido: {cfg.compute_type!r} (usa {opts})")


def load() -> Config:
    if not CONFIG_FILE.exists():
        return Config()
    with CONFIG_FILE.open("rb") as f:
        data = tomllib.load(f)
    known = {f.name for f in fields(Config)}
    for key in data.keys() - known:
        log.warning("Clave desconocida en %s: %s", CONFIG_FILE, key)
    return Config(**{k: v for k, v in data.items() if k in known})


def write_default(overwrite: bool = False) -> Path:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    if overwrite or not CONFIG_FILE.exists():
        CONFIG_FILE.write_text(DEFAULT_TOML)
    return CONFIG_FILE


def set_value(key: str, value: str) -> None:
    """Cambia una línea `key = ...` del archivo de config conservando los comentarios."""
    write_default()
    lines = CONFIG_FILE.read_text().splitlines()
    for i, line in enumerate(lines):
        if line.split("=", 1)[0].strip() == key:
            lines[i] = f"{key} = {value}"
            break
    else:
        lines.append(f"{key} = {value}")
    CONFIG_FILE.write_text("\n".join(lines) + "\n")
