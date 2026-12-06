# Vozi

Dictado por voz **local** para Linux: pulsas **F8**, hablas, pulsas **F8** (o **F9**) otra vez y el texto
queda en el portapapeles, o se pega solo en la ventana activa. Funciona 100 % en tu computadora con
**NVIDIA Parakeet TDT 0.6B v3** (vía [onnx-asr](https://github.com/istupakov/onnx-asr), por defecto) o
**Whisper** (vía [faster-whisper](https://github.com/SYSTRAN/faster-whisper)), sin enviar audio a internet.

Pensado para Linux con PipeWire y Wayland (GNOME, KDE, Hyprland, Sway).

## Qué lo hace rápido y preciso

- **Sin usarlo no hace nada:** el servicio queda dormido esperando en un socket Unix.
- **El micrófono se abre solo mientras grabas** (`pw-record --raw`).
- **Preprocesado de audio limpio:** antes del VAD o del modelo, aplica un filtro pasa-altos (~50–90 Hz) para quitar
  zumbidos de escritorio/ventilador y normaliza la ganancia si hablas bajo; si Silero VAD descarta voz audible,
  reintenta automáticamente sin recortar.
- **Motor híbrido (`parakeet-v3` o `faster-whisper`):**
  - **`parakeet-v3` (por defecto):** modelo no autorregresivo TDT INT8 en ONNX Runtime para 25 idiomas europeos
    (español e inglés incluidos). Puntúa y capitaliza de forma nativa y no sufre las alucinaciones en silencios
    propias de la ventana fija de 30 s de Whisper.
  - **`faster-whisper` (`small`, `medium`, `large-v3-turbo`):** útil si necesitas otros idiomas (99+ soportados),
    `initial_prompt` personalizado o máxima precisión sin importar la latencia. Incluye encoder de longitud dinámica
    para modelos ligeros y reintento con ventana completa si detecta repetición o baja confianza.
- **Transcripción anticipada:** mientras sigues hablando, cada pausa natural (>10 s acumulados) se transcribe en
  segundo plano para que al terminar solo quede la última frase.
- **Portapapeles respetuoso en Wayland:** al usar pegado automático sincroniza la selección antes de enviar teclas
  y opcionalmente (`restore_clipboard = true`) restaura tu portapapeles previo (texto o imagen).

## Rendimiento medido (CPU)

Benchmark real en **Intel Core i5-1345U** (12 hilos, sin GPU dedicada, `compute_type = "int8"`), dictando en español
mexicano con términos técnicos (`GitHub`, `pytest`, `Cloudflare`, `Wayland`, `PipeWire`, `PostgreSQL`):

| Modelo | Carga en caché | RAM pico | Latencia (clips 5–16 s) | RTF | WER técnico | Cuándo elegirlo |
|---|---|---|---|---|---|---|
| **`parakeet-v3`** *(por defecto)* | 3.43 s | 1.54 GB | **0.72 – 1.42 s** | **0.09 – 0.15** | **13 – 19 %** | Mejor equilibrio velocidad / precisión |
| `small` (Whisper) | **1.11 s** | **626 MB** | 0.50 – 1.54 s | 0.09 – 0.11 | 24 – 26 % | Equipos con poca RAM (<8 GB) |
| `large-v3-turbo` (Whisper) | 12.14 s | 2.32 GB | 8.86 – 9.46 s | 0.57 – 1.88 | **8 – 10 %** | Máxima precisión en CPU sin prisa |

*(RTF = tiempo de procesamiento / duración del audio; menor es más rápido).*

## Instalación

```bash
git clone https://github.com/diegoZN1/vozi.git
cd vozi
./install.sh
```

El instalador:
- detecta `dnf` (Fedora), `apt` (Debian/Ubuntu), `pacman` (Arch) o `zypper` (openSUSE) e instala lo que falte
  (`pipewire-utils`, `wl-clipboard`, `libnotify`, `uv`);
- instala `vozi` aislado en `~/.local/bin` con `uv` (Python 3.12–3.14);
- descarga el modelo configurado en `~/.cache/huggingface` la primera vez;
- crea y arranca el servicio de usuario `vozi.service` (`systemd`);
- en GNOME añade los atajos **F8** (grabar/terminar) y **F9** (terminar).

Si usas **KDE, Hyprland o Sway**, el instalador continúa sin error y solo debes asignar en tu escritorio un atajo
global al comando:

```text
~/.local/bin/vozi toggle
```

Otras teclas en GNOME: `./install.sh --key '<Super>h' --stop-key ''` (`''` = sin atajo).

### Pegado automático (opcional)

Por defecto el texto se copia al portapapeles. Para que además se pegue solo donde está el cursor:

```bash
vozi setup-paste
```

En Wayland una app no puede enviar teclas a otras ventanas. Vozi crea un teclado virtual (`/dev/uinput`) que pulsa
**Shift+Insert** (funciona en navegadores, editores y terminales). Si quieres además restaurar tu portapapeles anterior
tras pegar, activa `vozi config restore_clipboard true`. Para configurarlo se instala una regla udev que da acceso de
tu sesión a `/dev/uinput` (pide contraseña una vez). Para quitarlo: `vozi setup-paste --off`.

## Uso

| Acción | Cómo |
|---|---|
| Empezar a dictar | **F8**: suena una burbuja que sube y el sistema muestra el ícono del micrófono |
| Terminar | **F8** o **F9**: suena una burbuja que baja mientras se transcribe |
| Texto listo | suena un doble *pop*: ya está pegado o listo en el portapapeles |
| Cancelar | `vozi cancel` |
| Ver estado | `vozi status` |
| Último texto | `vozi last` |
| Elegir micrófono | `vozi devices` y luego `vozi config input_device <nombre>` |
| Registro en vivo | `vozi logs` |
| Probar con un archivo | `vozi transcribe audio.wav` |

Sin configurar nada usa el micrófono predeterminado de PipeWire / GNOME (*Configuración → Sonido → Entrada*).

### Sonidos

Hay tres estilos, todos sintetizados en memoria (sin archivos de audio):

| Estilo | Cómo suena |
|---|---|
| `burbuja` *(por defecto)* | burbujas suaves que suben y bajan, como en una app de mensajería |
| `moderno` | notas de vidrio en quintas con un poco de reverb |
| `clasico` | pitidos simples |

Escúchalos con `vozi sounds` y elige uno con `vozi config sound_theme moderno`.
Para silenciarlos: `vozi config sounds false`.

## Configuración

`~/.config/vozi/config.toml`. Para verla: `vozi config`. Para cambiar una opción (valida antes de guardar y reinicia
el servicio automáticamente): `vozi config <opción> <valor>`.

| Opción | Por defecto | Descripción |
|---|---|---|
| `model` | `"parakeet-v3"` | `"parakeet-v3"`, `"small"`, `"medium"`, `"large-v3-turbo"` o ruta local |
| `compute_type` | `"int8"` | `"int8"` o `"float32"` |
| `language` | `"es"` | Idioma para Whisper (`""` = detección automática; Parakeet v3 autodetecta) |
| `beam_size` | `1` | `1` a `5` (solo Whisper) |
| `initial_prompt` | `""` | Contexto de jerga o nombres propios (solo Whisper) |
| `vad` | `true` | Filtra silencios con Silero VAD (con reintento automático si hay voz suave) |
| `threads` | `0` | `0` = la mitad de los hilos lógicos (óptimo en CPUs híbridas) |
| `unload_after_min` | `0` | Libera la RAM tras N minutos sin uso; se recarga solo mientras hablas |
| `input_device` | `""` | Micrófono de PipeWire (`vozi devices`) |
| `paste` / `paste_keys` | `false` / `"shift+insert"` | Pegado automático (`ctrl+v`, `ctrl+shift+v`, `shift+insert`) |
| `restore_clipboard` | `false` | Restaura lo que tenías en el portapapeles después de pegar (`true` para activar) |
| `sounds` / `sound_theme` | `true` / `"burbuja"` | Sonidos de estado |
| `notifications` | `true` | Notificaciones de escritorio |

## Solución de problemas

- **F8 no hace nada:** ejecuta `vozi status`. Si el servicio no corre: `systemctl --user restart vozi` y revisa
  `vozi logs`. Si `status` funciona, revisa el atajo en *Configuración → Teclado* (en portátiles prueba `Fn+F8`).
- **Graba silencio o dice "No se detectó voz":** comprueba el micrófono con `vozi devices` y el nivel de entrada en
  GNOME/pavucontrol.
- **No pega en una app concreta:** prueba `vozi config paste_keys ctrl+v`.

## Desinstalar

```bash
vozi uninstall && uv tool uninstall vozi
rm -rf ~/.config/vozi ~/.cache/huggingface/hub/models--*parakeet* ~/.cache/huggingface/hub/models--Systran--faster-whisper-*
```

## Licencia y atribuciones

[MIT](LICENSE): puedes usar, modificar y redistribuir el código, incluso con fines comerciales, conservando el
aviso de copyright. Se ofrece sin garantía.

Componentes de terceros, todos con licencias permisivas:

| Componente | Licencia |
|---|---|
| [onnx-asr](https://github.com/istupakov/onnx-asr) y ONNX Runtime | MIT |
| [NVIDIA Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) (ONNX vía `istupakov/parakeet-tdt-0.6b-v3-onnx`) | CC-BY-4.0 |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) y [CTranslate2](https://github.com/OpenNMT/CTranslate2) | MIT |
| Modelos [Whisper](https://github.com/openai/whisper) de OpenAI (convertidos por SYSTRAN) | MIT |
| [Silero VAD](https://github.com/snakers4/silero-vad) | MIT |
| NumPy, PyAV | BSD |
| tokenizers, huggingface_hub | Apache-2.0 |

Vozi no está afiliado con NVIDIA ni con OpenAI.

## Estructura

```text
src/vozi/
  cli.py       órdenes; las del atajo solo importan `socket` para responder en milisegundos
  daemon.py    servicio: socket Unix, estados y transcripción anticipada
  engine.py    motor híbrido (Parakeet TDT ONNX + faster-whisper)
  audio.py     DSP ligero en NumPy: pasa-altos, normalización y nivel dBFS
  recorder.py  grabación con pw-record --raw (PipeWire) y búfer thread-safe
  output.py    portapapeles (wl-copy/wl-paste), restauración y teclado virtual uinput
  feedback.py  sonidos sintetizados (burbuja, moderno, clásico) y notificaciones
  install.py   servicio systemd, atajos de GNOME y regla udev
  config.py    configuración TOML y validación
tests/         suite de pruebas unitarias con pytest
```
