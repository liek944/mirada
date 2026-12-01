"""Traducciones de la interfaz (español / inglés), sin dependencias de Qt."""
from __future__ import annotations

LANGUAGES: tuple[tuple[str, str], ...] = (
    ("es", "Español"),
    ("en", "English"),
)
LANG_CODES: tuple[str, ...] = tuple(code for code, _ in LANGUAGES)

_SAMPLE_ES = """# Apertura
Hola a todos, gracias por estar aquí.
Hoy les voy a mostrar cómo funciona Mirada, un teleprompter para Linux.

# Cómo funciona
El texto avanza mientras hablas y se detiene cuando haces una pausa.
Si pasas el mouse por encima, se pausa. Con las flechas cambias la velocidad.

# Cierre
Las líneas que empiezan con # crean secciones. Puedes saltar entre ellas con las teclas 1 a 9.
¡Gracias!
"""

_SAMPLE_EN = """# Opening
Hello everyone, thanks for being here.
Today I'm going to show you how Mirada works, a teleprompter for Linux.

# How it works
The text scrolls while you speak and stops when you pause.
Hover over it with the mouse to pause. Use the arrow keys to change speed.

# Closing
Lines starting with # create sections. You can jump between them with keys 1 to 9.
Thank you!
"""

_HELP_ES = """Atajos en el prompter:
  Espacio        pausar / reanudar
  ↑ / ↓          más rápido / más lento
  RePág / AvPág  sección anterior / siguiente
  1-9            saltar a la sección N
  Inicio         volver al principio (con cuenta regresiva)
  V              activar / desactivar seguimiento por voz
  M              modo espejo
  + / -          tamaño de letra
  N              alternar modo notch / flotante
  ← / →          mover el notch para alinearlo con la cámara (Shift: más rápido)
  Esc            cerrar prompter
Rueda del mouse: desplazamiento manual. Pasar el mouse encima: pausa."""

_HELP_EN = """Prompter shortcuts:
  Space          pause / resume
  ↑ / ↓          faster / slower
  PgUp / PgDn    previous / next section
  1-9            jump to section N
  Home           back to the start (with countdown)
  V              toggle voice tracking
  M              mirror mode
  + / -          font size
  N              toggle notch / floating mode
  ← / →          move notch to align with camera (Shift: faster)
  Esc            close prompter
Mouse wheel: manual scroll. Hover mouse: pause."""

# Cada clave mapea a (español, inglés).
TEXTS: dict[str, tuple[str, str]] = {
    "sample": (_SAMPLE_ES, _SAMPLE_EN),
    "section.default": ("Sección {n}", "Section {n}"),
    "cli.usage": (
        "Uso: mirada [--start] [--version]\n  --start   abre el prompter directamente",
        "Usage: mirada [--start] [--version]\n  --start   open the prompter directly",
    ),
    "help.body": (_HELP_ES, _HELP_EN),
    "help.title": ("Ayuda de Mirada", "Mirada Help"),
    "help.remote": (
        "\n\nControl remoto: abre en tu teléfono\n{url}",
        "\n\nRemote control: open on your phone\n{url}",
    ),
    "help.remote_error": (
        "\n\nControl remoto no disponible:\n{err}",
        "\n\nRemote control unavailable:\n{err}",
    ),
    "editor.placeholder": (
        "Escribe o pega tu guion aquí. Usa # Título para crear secciones.",
        "Write or paste your script here. Use # Title to create sections.",
    ),
    "toolbar.main": ("Principal", "Main"),
    "action.start": ("▶ Iniciar prompter", "▶ Start prompter"),
    "action.stop": ("■ Detener", "■ Stop"),
    "action.open": ("Abrir…", "Open…"),
    "action.save": ("Guardar", "Save"),
    "action.save_as": ("Guardar como…", "Save as…"),
    "action.settings": ("Ajustes", "Settings"),
    "action.help": ("Ayuda", "Help"),
    "file.open_title": ("Abrir guion", "Open script"),
    "file.open_filter": ("Texto (*.txt *.md);;Todos (*)", "Text (*.txt *.md);;All (*)"),
    "file.save_title": ("Guardar guion", "Save script"),
    "file.save_default": ("guion.md", "script.md"),
    "file.save_filter": ("Markdown (*.md);;Texto (*.txt)", "Markdown (*.md);;Text (*.txt)"),
    "file.open_error": (
        "No se pudo abrir {path}: {err}",
        "Could not open {path}: {err}",
    ),
    "file.save_error": (
        "No se pudo guardar {path}: {err}",
        "Could not save {path}: {err}",
    ),
    "status.saved": ("Guardado en {path}", "Saved to {path}"),
    "status.no_mic": (
        "Micrófono no disponible, avance a velocidad fija: {err}",
        "Microphone unavailable, scrolling at fixed speed: {err}",
    ),
    "status.words_fallback": (
        "Seguimiento por palabras no disponible, avance por volumen: {err}",
        "Word tracking unavailable, falling back to volume: {err}",
    ),
    "status.summary": (
        "{words} palabras · ~{mins:.1f} min a 140 ppm · {n} secciones",
        "{words} words · ~{mins:.1f} min at 140 wpm · {n} sections",
    ),
    "status.remote": (" · Remoto: {url}", " · Remote: {url}"),
    "status.remote_error": (" · Error remoto: {err}", " · Remote error: {err}"),
    "status.no_audio": (" · Sin audio (instala PortAudio)", " · No audio (install PortAudio)"),
    "settings.title": ("Ajustes de Mirada", "Mirada Settings"),
    "settings.language": ("Idioma", "Language"),
    "settings.mode": ("Modo", "Mode"),
    "settings.mode_notch": ("Notch (franja bajo la cámara)", "Notch (strip under the camera)"),
    "settings.mode_floating": ("Ventana flotante", "Floating window"),
    "settings.screen": ("Pantalla", "Screen"),
    "settings.screen_auto": ("Automática (pantalla principal)", "Automatic (primary screen)"),
    "settings.screen_primary": (" (principal)", " (primary)"),
    "settings.screen_disconnected": ("{name} (no conectada)", "{name} (disconnected)"),
    "settings.camera": ("Posición de la cámara", "Camera position"),
    "settings.cam_center": ("Centro", "Center"),
    "settings.cam_left": ("Izquierda", "Left"),
    "settings.cam_right": ("Derecha", "Right"),
    "settings.cam_custom": ("Personalizada", "Custom"),
    "settings.cam_tooltip": (
        "0 % = borde izquierdo, 100 % = borde derecho.\nEn el prompter también puedes usar ← / →.",
        "0 % = left edge, 100 % = right edge.\nIn the prompter you can also use ← / →.",
    ),
    "settings.panel": ("Panel", "Panel"),
    "settings.panel_below": ("Bajo el panel superior (recomendado)", "Below top panel (recommended)"),
    "settings.panel_over": (
        "Sobre el panel (si el panel se oculta solo)",
        "Over panel (for auto-hiding panels)",
    ),
    "settings.panel_detected": ("Panel superior detectado: {h} px", "Top panel detected: {h} px"),
    "settings.panel_none": (
        "No se detectó un panel en el borde superior de esta pantalla.",
        "No panel detected at the top edge of this screen.",
    ),
    "settings.notch_size": ("Tamaño del notch", "Notch size"),
    "settings.notch_w_suffix": (" % del ancho", " % of width"),
    "settings.notch_h_suffix": (" px de alto", " px height"),
    "settings.font_size": ("Tamaño de letra", "Font size"),
    "settings.text_color": ("Color del texto", "Text color"),
    "settings.bg_opacity": ("Opacidad del fondo", "Background opacity"),
    "settings.speed": ("Velocidad por defecto", "Default speed"),
    "settings.voice": ("Voz", "Voice"),
    "settings.voice_check": ("Avanzar solo mientras hablo", "Scroll only while speaking"),
    "settings.voice_unavail": (
        "Seguimiento por voz no disponible (falta PortAudio)",
        "Voice tracking unavailable (PortAudio missing)",
    ),
    "settings.voice_mode": ("Modo de voz", "Voice mode"),
    "settings.voice_mode_volume": ("Por volumen", "By volume"),
    "settings.voice_mode_words": ("Por palabras (sin conexión)", "By words (offline)"),
    "settings.speech_lang": ("Idioma de voz", "Speech language"),
    "settings.speech_lang_auto": ("Automático (según interfaz)", "Automatic (match interface)"),
    "settings.model": ("Modelo de voz", "Speech model"),
    "settings.model_no_engine": ("Motor sherpa-onnx no instalado", "sherpa-onnx engine not installed"),
    "settings.model_ready": ("Instalado · {name}", "Installed · {name}"),
    "settings.model_missing": ("No descargado · {name}", "Not downloaded · {name}"),
    "settings.model_download": ("Descargar ({size} MB)", "Download ({size} MB)"),
    "settings.model_cancel": ("Cancelar descarga", "Cancel download"),
    "settings.model_delete": ("Eliminar", "Delete"),
    "settings.model_downloading": ("Descargando… {progress}", "Downloading… {progress}"),
    "settings.model_cancelled": ("Descarga cancelada", "Download cancelled"),
    "settings.model_error": ("Error: {err}", "Error: {err}"),
    "settings.sensitivity": ("Sensibilidad del micrófono", "Microphone sensitivity"),
    "settings.calib_btn": ("Calibrar con 3 s de silencio", "Calibrate with 3 s of silence"),
    "settings.calib_tooltip": (
        "Mide el ruido de fondo (ventilador, teclado, calle) y ajusta la sensibilidad.",
        "Measures background noise (fan, keyboard, street) and adjusts sensitivity.",
    ),
    "settings.mic": ("Micrófono", "Microphone"),
    "settings.mic_default": ("Predeterminado del sistema", "System default"),
    "settings.countdown": ("Cuenta regresiva", "Countdown"),
    "settings.hover": ("Pausar al pasar el mouse", "Pause on mouse hover"),
    "settings.mirror": (
        "Modo espejo (para teleprompter con cristal)",
        "Mirror mode (for beam-splitter glass)",
    ),
    "settings.remote": ("Remoto", "Remote"),
    "settings.remote_check": (
        "Activar control remoto desde el teléfono (misma red Wi-Fi)",
        "Enable phone remote control (same Wi-Fi network)",
    ),
    "settings.port": ("Puerto", "Port"),
    "settings.calib_err": (
        "No se pudo abrir el micrófono: {err}",
        "Could not open microphone: {err}",
    ),
    "settings.calib_silence": (
        "Silencio, por favor: midiendo el ruido de fondo…",
        "Silence, please: measuring background noise…",
    ),
    "settings.calib_measuring": ("Midiendo… {left}", "Measuring… {left}"),
    "settings.calib_no_audio": (
        "No llegó audio del micrófono. Revisa que esté conectado y sin silenciar.",
        "No audio received from microphone. Check that it is connected and unmuted.",
    ),
    "settings.calib_noisy": (
        "Hay mucho ruido de fondo: dejé la sensibilidad al mínimo. Usa audífonos con "
        "micrófono o desactiva la voz (V) y avanza a velocidad fija.",
        "Too much background noise: sensitivity set to minimum. Use a headset "
        "microphone or turn off voice tracking (V) for fixed speed.",
    ),
    "settings.calib_done": (
        "Listo: ruido de fondo {noise} %, sensibilidad ajustada a {sens}. Pulsa Aceptar para guardar.",
        "Done: background noise {noise} %, sensitivity set to {sens}. Click OK to save.",
    ),
    "btn.ok": ("Aceptar", "OK"),
    "btn.cancel": ("Cancelar", "Cancel"),
    "prompter.menu_pause": ("Pausar / reanudar (Espacio)", "Pause / resume (Space)"),
    "prompter.menu_restart": ("Desde el inicio (Inicio)", "Back to start (Home)"),
    "prompter.menu_section": ("Ir a sección", "Jump to section"),
    "prompter.menu_mode": ("Cambiar modo notch / flotante (N)", "Toggle notch / floating mode (N)"),
    "prompter.menu_mirror": ("Espejo (M)", "Mirror (M)"),
    "prompter.menu_close": ("Cerrar (Esc)", "Close (Esc)"),
    "prompter.status_voice": (" · voz", " · voice"),
    "prompter.status_words": ("palabras", "words"),
    "prompter.status_no_mic": (" · sin micrófono", " · no mic"),
    "prompter.status_hover": (" · pausa (mouse)", " · paused (mouse)"),
    "remote.title": ("Mirada remoto", "Mirada remote"),
    "remote.heading": ("Mirada · control remoto", "Mirada · remote control"),
    "remote.toggle": ("⏯ Pausa / seguir", "⏯ Pause / resume"),
    "remote.prev": ("⏮ Sección", "⏮ Section"),
    "remote.next": ("Sección ⏭", "Section ⏭"),
    "remote.slower": ("− Lento", "− Slower"),
    "remote.faster": ("+ Rápido", "+ Faster"),
    "remote.back": ("↑ Retroceder", "↑ Back"),
    "remote.fwd": ("↓ Avanzar", "↓ Forward"),
    "remote.restart": ("↺ Desde el inicio", "↺ Back to start"),
    "remote.st_paused": ("En pausa", "Paused"),
    "remote.st_running": ("Corriendo", "Running"),
    "remote.st_closed": ("Prompter cerrado", "Prompter closed"),
    "remote.st_speed": (" · velocidad ", " · speed "),
    "remote.st_disconnected": ("Sin conexión con Mirada", "Disconnected from Mirada"),
    "remote.port_error": (
        "No se pudo abrir el puerto {port}: {err}",
        "Could not open port {port}: {err}",
    ),
}


def tr(lang: str, key: str, **kwargs: object) -> str:
    es, en = TEXTS[key]
    text = en if lang == "en" else es
    return text.format(**kwargs) if kwargs else text
