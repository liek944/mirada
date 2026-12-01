"""Arranca la interfaz sin pantalla (QT_QPA_PLATFORM=offscreen)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

QtWidgets = pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_main_window_and_prompter(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from mirada.app import MainWindow
    from mirada.settings import SettingsDialog

    w = MainWindow()
    w.conf["voice"] = False
    w.start_prompter()
    p = w.prompter
    assert p is not None and len(p.section_y) == 3
    p.jump_section(2)
    assert p.current_section() == 2
    p.toggle_mode()
    assert w.conf["mode"] == "floating"
    p.grab()                                   # ejecuta paintEvent
    SettingsDialog(w.conf, w).apply()
    w.stop_prompter()
    w.close()
    assert (tmp_path / "mirada" / "config.json").exists()


def test_camera_keys_and_battery_timer(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QGuiApplication, QKeyEvent

    from mirada.app import MainWindow
    from mirada.prompter import FPS_IDLE, FPS_MOVING

    w = MainWindow()
    w.conf.update(voice=False, mode="notch", camera_x_pct=50, countdown=0)
    w.start_prompter()
    p = w.prompter
    scr = QGuiApplication.primaryScreen().geometry()
    center = p.geometry().center().x()
    assert abs(center - scr.center().x()) <= 2

    def key(k, mod=Qt.KeyboardModifier.NoModifier):
        p.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, k, mod))

    key(Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
    assert w.conf["camera_x_pct"] == 55
    assert p.geometry().center().x() > center
    key(Qt.Key.Key_Left)
    assert w.conf["camera_x_pct"] == 54

    # en pausa y sin voz, el temporizador baja de frecuencia
    p.paused = True
    p.countdown_end = 0
    p.tick()
    assert p.timer.interval() == FPS_IDLE
    key(Qt.Key.Key_Space)            # reanudar
    p.tick()
    assert p.timer.interval() == FPS_MOVING

    # el ajuste muestra la pantalla y no rompe al aplicar
    from mirada.settings import SettingsDialog
    d = SettingsDialog(w.conf, w)
    assert d.screen_box.count() >= 2
    d.cam_preset.setCurrentIndex(d.cam_preset.findData("right"))
    d._preset_chosen(0)
    d.apply()
    assert w.conf["camera_x_pct"] == 85
    w.stop_prompter()
    w.close()


def test_calibration_flow(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from mirada import settings as st
    from mirada.config import load_conf

    def fake_start(self, device=""):
        self.stream = object()
        return True

    def tick_with_audio(ms, fn):
        # cada segundo simulado llegan bloques de audio con ruido de ventilador
        if d._calib_meter is not None:
            for _ in range(20):
                d._calib_meter.feed(0.36, now=0.0)
        fn()

    monkeypatch.setattr(st, "AUDIO_OK", True)
    monkeypatch.setattr(st.VoiceMeter, "start", fake_start)
    monkeypatch.setattr(st.VoiceMeter, "stop", lambda self: None)
    monkeypatch.setattr(st.QTimer, "singleShot", staticmethod(tick_with_audio))
    d = st.SettingsDialog(load_conf())
    d.sens.setValue(100)
    d.start_calibration()
    assert d.calib_btn.isEnabled()
    assert d.sens.value() < 60
    assert "Listo" in d.calib_msg.text()

    # cerrar el diálogo a mitad de la medición no debe fallar
    monkeypatch.setattr(st.QTimer, "singleShot", staticmethod(lambda ms, fn: None))
    d.start_calibration()
    d.reject()
    d._calib_tick()


def test_switch_language_to_english(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from mirada.app import MainWindow
    from mirada.settings import SettingsDialog

    w = MainWindow()
    w.conf["voice"] = False
    assert w._actions[0][0].text() == "▶ Iniciar prompter"

    d = SettingsDialog(w.conf, w)
    d.language.setCurrentIndex(d.language.findData("en"))
    d.apply()
    w.apply_language("es")

    assert w.conf["language"] == "en"
    assert w._actions[0][0].text() == "▶ Start prompter"
    assert "words" in w.status.currentMessage()
    assert "# Opening" in w.editor.toPlainText()

    # Reopening Settings shows English UI
    d_en = SettingsDialog(w.conf, w)
    assert d_en.windowTitle() == "Mirada Settings"
    assert d_en.mode.itemText(1) == "Floating window"

    # Switching back does not overwrite user-edited text
    w.editor.setPlainText("# My custom script\nHello")
    w.conf["language"] = "es"
    w.apply_language("en")
    assert w.editor.toPlainText() == "# My custom script\nHello"

    w.close()


def test_prompter_disconnects_screen_signals_on_close(qapp, tmp_path, monkeypatch):
    import gc
    import warnings
    import weakref

    from PySide6.QtCore import QRect
    from PySide6.QtGui import QGuiApplication

    from mirada.audio import VoiceMeter
    from mirada.config import load_conf
    from mirada.prompter import Prompter

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    conf = load_conf()
    conf["voice"] = False
    p = Prompter(conf, "# Uno\nTexto", VoiceMeter())
    ref = weakref.ref(p)
    p.show()
    assert len(p._watched_screens) >= 1
    p._schedule_apply()

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        p.close()
        del p
        qapp.processEvents()
        gc.collect()
        scr = QGuiApplication.primaryScreen()
        assert scr is not None
        scr.geometryChanged.emit(QRect(0, 0, 800, 600))
        scr.availableGeometryChanged.emit(QRect(0, 0, 800, 560))
        qapp.primaryScreenChanged.emit(scr)
        qapp.processEvents()

    assert ref() is None
    assert not [w for w in caught if issubclass(w.category, RuntimeWarning)]


def test_prompter_build_doc_rejects_and_escapes_bad_colors(qapp, tmp_path, monkeypatch):
    from mirada.audio import VoiceMeter
    from mirada.config import DEFAULTS, load_conf
    from mirada.prompter import Prompter

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    conf = load_conf()
    conf["voice"] = False
    conf["accent_color"] = '#000"><b>INJECT_HEAD</b><p style="'
    conf["text_color"] = '#fff"><b>INJECT_BODY</b><p style="'
    p = Prompter(conf, "# Title\nBody", VoiceMeter())
    plain = p.doc.toPlainText()
    assert "INJECT_HEAD" not in plain
    assert "INJECT_BODY" not in plain
    assert "Title" in plain and "Body" in plain
    html_out = p.doc.toHtml().lower()
    assert DEFAULTS["accent_color"] in html_out
    assert DEFAULTS["text_color"] in html_out
    p.close()
    qapp.processEvents()


def test_no_screen_guards_and_notch_height_range(qapp, tmp_path, monkeypatch):
    from mirada import prompter as pr
    from mirada import settings as st
    from mirada.audio import VoiceMeter
    from mirada.config import RANGES, load_conf

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    conf = load_conf()
    conf["voice"] = False
    conf["notch_height"] = 1200

    d = st.SettingsDialog(conf)
    assert d.nh.maximum() == RANGES["notch_height"][1] == 1200
    assert d.nh.value() == 1200
    d.apply()
    assert conf["notch_height"] == 1200

    monkeypatch.setattr(st, "target_screen", lambda _c: None)
    d.update_panel_hint()
    assert d.panel_hint.text() == ""
    d.close()

    p = pr.Prompter(conf, "# Uno\nHola", VoiceMeter())
    geom_before = p.geometry()
    monkeypatch.setattr(pr, "target_screen", lambda _c: None)
    p.apply_mode()
    assert p.geometry() == geom_before
    p.close()
    qapp.processEvents()


def test_atomic_dirty_autosave(qapp, tmp_path, monkeypatch):
    from pathlib import Path

    from mirada.app import MainWindow
    from mirada.config import script_file

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    replaces: list[tuple[Path, Path]] = []
    real_replace = Path.replace

    def spy_replace(self, target):
        replaces.append((self, Path(target)))
        return real_replace(self, target)

    monkeypatch.setattr(Path, "replace", spy_replace)
    w = MainWindow()
    assert not w._dirty
    w.save_internal()
    assert not script_file().exists()
    assert replaces == []

    w.editor.setPlainText("# Nuevo\nHola")
    assert w._dirty
    w.save_internal()
    assert not w._dirty
    assert script_file().read_text(encoding="utf-8") == "# Nuevo\nHola"
    assert not script_file().with_suffix(".md.tmp").exists()
    assert len(replaces) == 1
    assert replaces[0][0].name == "guion.md.tmp" and replaces[0][1] == script_file()

    # Sin cambios adicionales no vuelve a escribir en disco.
    w.save_internal()
    assert len(replaces) == 1

    # Si falla replace(), conserva _dirty y el guion anterior intacto.
    def fail_replace(self, target):
        raise OSError("disk full")

    monkeypatch.setattr(Path, "replace", fail_replace)
    w.editor.setPlainText("# Fallo\nTexto")
    w.save_internal()
    assert w._dirty
    assert script_file().read_text(encoding="utf-8") == "# Nuevo\nHola"

    monkeypatch.setattr(Path, "replace", real_replace)
    w.close()


def test_file_io_errors_show_localized_warning(qapp, tmp_path, monkeypatch):
    from mirada import app as app_mod

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    warnings_shown: list[tuple[str, str]] = []
    monkeypatch.setattr(app_mod.QMessageBox, "warning",
                        staticmethod(lambda _p, title, msg: warnings_shown.append((title, msg))))

    w = app_mod.MainWindow()
    orig_text = w.editor.toPlainText()
    orig_title = w.windowTitle()

    missing = tmp_path / "no-existe.md"
    monkeypatch.setattr(app_mod.QFileDialog, "getOpenFileName", staticmethod(lambda *a: (str(missing), "")))
    w.open_file()
    assert w.path is None
    assert w.editor.toPlainText() == orig_text
    assert len(warnings_shown) == 1 and "No se pudo abrir" in warnings_shown[0][1]
    assert "No se pudo abrir" in w.status.currentMessage()

    # Guardar en un directorio dispara OSError y no pisa self.path ni el título.
    monkeypatch.setattr(app_mod.QFileDialog, "getSaveFileName", staticmethod(lambda *a: (str(tmp_path), "")))
    assert w.save_as() is False
    assert w.path is None
    assert w.windowTitle() == orig_title
    assert len(warnings_shown) == 2 and "No se pudo guardar" in warnings_shown[1][1]

    w.conf["language"] = "en"
    w.path = tmp_path
    assert w.save_file() is False
    assert "Could not save" in warnings_shown[2][1]
    w.close()


def test_open_settings_updates_live_voice(qapp, tmp_path, monkeypatch):
    from mirada import app as app_mod

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    w = app_mod.MainWindow()
    w.conf.update(voice=False, input_device="")
    w.start_prompter()

    events: list[tuple[str, str]] = []
    fail_next = False

    def fake_start(device=""):
        events.append(("start", device))
        if fail_next:
            w.voice.stream = None
            w.voice.error = "mic busy"
            return False
        w.voice.stream = object()
        w.voice.error = ""
        return True

    def fake_stop():
        events.append(("stop", ""))
        w.voice.stream = None

    monkeypatch.setattr(w.voice, "start", fake_start)
    monkeypatch.setattr(w.voice, "stop", fake_stop)
    monkeypatch.setattr(app_mod.SettingsDialog, "exec", lambda self: 1)

    def run_settings(**changes):
        monkeypatch.setattr(app_mod.SettingsDialog, "apply", lambda self: self.conf.update(changes))
        w.open_settings()

    run_settings(voice=True, input_device="")
    assert events == [("start", "")]

    # Mismo dispositivo y stream activo: no reinicia el micrófono.
    run_settings(font_size=28)
    assert events == [("start", "")]

    # Cambio de micrófono: reinicia con el nuevo dispositivo.
    run_settings(input_device="2")
    assert events == [("start", ""), ("start", "2")]

    # Desactivar voz: detiene el micrófono.
    run_settings(voice=False)
    assert events == [("start", ""), ("start", "2"), ("stop", "")]

    # Reactivar con fallo de micrófono: muestra aviso en la barra de estado.
    fail_next = True
    run_settings(voice=True, input_device="3")
    assert events[-1] == ("start", "3")
    assert "mic busy" in w.status.currentMessage()

    w.stop_prompter()
    w.close()


def test_prompter_scroll_clamped_to_max_offset(qapp, tmp_path, monkeypatch):
    from types import SimpleNamespace

    from PySide6.QtCore import QPoint

    from mirada.audio import VoiceMeter
    from mirada.config import load_conf
    from mirada.prompter import Prompter

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    conf = load_conf()
    conf.update(voice=False, countdown=0)
    p = Prompter(conf, "# Uno\n" + ("Linea de prueba.\n" * 6), VoiceMeter())
    hi = p.max_offset()
    assert hi > 0.0

    for _ in range(int(hi / max(1.0, p.text_rect().height() * 0.5)) + 5):
        p.handle_remote("fwd", -1)
    assert p.offset == hi

    p.offset = hi - 1.0
    p._last -= 1.0
    p.tick()
    assert p.offset == hi

    for _ in range(int(hi / max(1.0, p.text_rect().height() * 0.5)) + 5):
        p.handle_remote("back", -1)
    assert p.offset == 0.0

    p.wheelEvent(SimpleNamespace(angleDelta=lambda: QPoint(0, -100000)))
    assert p.offset == hi
    p.wheelEvent(SimpleNamespace(angleDelta=lambda: QPoint(0, 100000)))
    assert p.offset == 0.0

    p.close()
    qapp.processEvents()


def test_state_timer_gated_by_remote(qapp, tmp_path, monkeypatch):
    from mirada.app import MainWindow

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    w = MainWindow()
    assert not w.state_timer.isActive()

    w.conf["remote"] = True
    w.conf["remote_port"] = 0
    w.apply_remote()
    assert w.remote.server is not None
    assert w.state_timer.isActive()
    assert len(w.remote.state["sections"]) == 3

    w.conf["remote"] = False
    w.apply_remote()
    assert w.remote.server is None
    assert not w.state_timer.isActive()

    # Si el servidor no pudo abrir el puerto, state_timer no se activa.
    w.conf["remote"] = True

    def fail_start(*a, **kw):
        w.remote.error = "port error"
        return ""

    monkeypatch.setattr(w.remote, "start", fail_start)
    w.apply_remote()
    assert w.remote.server is None
    assert w.remote_url == ""
    assert not w.state_timer.isActive()
    w.conf["remote"] = False
    w.close()


def test_remote_port_error_shown_as_error_not_url(qapp, tmp_path, monkeypatch):
    import socket

    from mirada import app as app_mod

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    infos: list[tuple[str, str]] = []
    monkeypatch.setattr(app_mod.QMessageBox, "information",
                        staticmethod(lambda _p, title, txt: infos.append((title, txt))))

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as busy:
        busy.bind(("0.0.0.0", 0))
        busy.listen(1)
        busy_port = busy.getsockname()[1]

        w = app_mod.MainWindow()
        w.conf["remote"] = True
        w.conf["remote_port"] = busy_port
        w.apply_remote()

        assert w.remote.server is None
        assert w.remote_url == ""
        assert str(busy_port) in w.remote.error
        assert f"Error remoto: {w.remote.error}" in w.status.currentMessage()
        assert "Remoto: " not in w.status.currentMessage()

        w.show_help()
        assert "Control remoto no disponible:" in infos[-1][1]
        assert str(busy_port) in infos[-1][1]
        assert "abre en tu teléfono" not in infos[-1][1]

        w.conf["language"] = "en"
        w.apply_remote()
        assert f"Remote error: {w.remote.error}" in w.status.currentMessage()
        w.show_help()
        assert "Remote control unavailable:" in infos[-1][1]
        assert "open on your phone" not in infos[-1][1]

        w.conf["remote"] = False
        w.apply_remote()
        assert w.remote.error == ""
        assert "Remote error:" not in w.status.currentMessage()
        w.close()


def test_prompter_fade_clipped_to_rounded_corners(qapp, tmp_path, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage

    from mirada.audio import VoiceMeter
    from mirada.config import load_conf
    from mirada.prompter import Prompter

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    for mode, height in (("notch", 60), ("notch", 150), ("floating", 200)):
        conf = load_conf()
        conf.update(voice=False, countdown=0, mode=mode, notch_height=height, float_geometry=[20, 20, 400, height])
        p = Prompter(conf, "# Uno\n" + ("Texto largo de prueba.\n" * 6), VoiceMeter())
        w, h = p.width(), p.height()
        img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        p.render(img)

        assert img.pixelColor(0, h - 1).alpha() == 0
        assert img.pixelColor(w - 1, h - 1).alpha() == 0
        assert img.pixelColor(w // 2, h // 2).alpha() > 0
        if mode == "floating":
            assert img.pixelColor(0, 0).alpha() == 0
            assert img.pixelColor(w - 1, 0).alpha() == 0
        p.close()
    qapp.processEvents()


class _FakeWordTracker:
    def __init__(self, active: bool = True, word_index: int = -1) -> None:
        self.active = active
        self.word_index = word_index
        self.seeks: list[int] = []
        self.paused_calls: list[bool] = []

    def seek(self, word_index: int) -> None:
        self.seeks.append(word_index)
        self.word_index = word_index

    def set_paused(self, paused: bool) -> None:
        self.paused_calls.append(paused)


def test_prompter_word_tracking_eases_to_word_and_syncs_manual_seek(qapp, tmp_path, monkeypatch):
    import time
    from types import SimpleNamespace

    from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
    from PySide6.QtGui import QEnterEvent, QKeyEvent

    from mirada.audio import VoiceMeter
    from mirada.config import load_conf
    from mirada.prompter import FPS_MOVING, FPS_VOICE, Prompter

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    conf = load_conf()
    conf.update(voice=True, voice_mode="words", countdown=0, hover_pause=True, notch_height=150)
    voice = VoiceMeter()
    voice.stream = object()
    tracker = _FakeWordTracker(active=True, word_index=-1)
    script = (
        "# Inicio\n"
        "Primera   linea   con   espacios multiples para probar el mapeo.\n"
        + ("Oracion de relleno para generar desplazamiento vertical suficiente.\n" * 6)
        + "# Final\n"
        + "Ultima palabra del guion completo.\n"
    )
    p = Prompter(conf, script, voice, tracker=tracker)
    assert p.using_word_tracking() is True
    assert len(p.words) > 10
    assert len(p.word_y) == len(p.words)
    assert p.word_y == sorted(p.word_y)
    assert tracker.seeks == [-1]

    # 1. Sin coincidencia (-1): no avanza y baja a FPS_VOICE
    p._last = time.monotonic() - 0.05
    p.tick()
    assert p.offset == 0.0
    assert p.timer.interval() == FPS_VOICE
    assert tracker.paused_calls[-1] is False

    # 2. Al avanzar word_index cerca del final, suaviza a FPS_MOVING y luego vuelve a FPS_VOICE
    target_idx = len(p.words) - 3
    expected_target = p.target_offset_for_word(target_idx)
    assert expected_target > 20.0
    tracker.word_index = target_idx
    p._last = time.monotonic() - 0.05
    p.tick()
    assert 0.0 < p.offset < expected_target
    assert p.timer.interval() == FPS_MOVING

    for _ in range(40):
        p._last = time.monotonic() - 0.1
        p.tick()
    assert p.offset == expected_target
    assert p.timer.interval() == FPS_VOICE

    # 3. Saltos manuales sincronizan _target_offset y tracker.seek(...)
    p.jump_section(1)
    expected_sec1 = next(i for i, w in enumerate(p.words) if w.block_index >= p.sections[1][1]) - 1
    assert tracker.seeks[-1] == expected_sec1
    assert p._target_offset == p.offset

    p.jump_section(0)
    assert tracker.seeks[-1] == -1
    assert p._target_offset == p.offset

    p.handle_remote("fwd", -1)
    assert p.offset > 0.0
    assert p._target_offset == p.offset
    assert tracker.seeks[-1] == p.word_index_for_offset(p.offset)

    p.handle_remote("back", -1)
    assert p.offset == 0.0
    assert p._target_offset == 0.0
    assert tracker.seeks[-1] == -1

    p.wheelEvent(SimpleNamespace(angleDelta=lambda: QPoint(0, -240)))
    assert p.offset > 0.0
    assert p._target_offset == p.offset
    assert tracker.seeks[-1] == p.word_index_for_offset(p.offset)

    # Desplazamiento horizontal (dy == 0) no debe reiniciar el tracker ni alterar offset/_target_offset
    offset_before = p.offset
    target_before = p._target_offset
    seeks_before = len(tracker.seeks)
    p.wheelEvent(SimpleNamespace(angleDelta=lambda: QPoint(120, 0)))
    assert p.offset == offset_before
    assert p._target_offset == target_before
    assert len(tracker.seeks) == seeks_before

    p.restart()
    assert p.offset == 0.0
    assert p._target_offset == 0.0
    assert tracker.seeks[-1] == -1

    # 4. Pausa con Espacio o hover llama a set_paused(True) y detiene el suavizado
    tracker.word_index = target_idx
    p._last = time.monotonic() - 0.05
    p.tick()
    paused_offset = p.offset
    assert 0.0 < paused_offset < expected_target

    p.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier))
    p._last = time.monotonic() - 0.05
    p.tick()
    assert p.paused is True
    assert tracker.paused_calls[-1] is True
    assert p.offset == paused_offset
    assert p.timer.interval() == FPS_VOICE

    p.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier))
    p.enterEvent(QEnterEvent(QPointF(10, 10), QPointF(10, 10), QPointF(10, 10)))
    p._last = time.monotonic() - 0.05
    p.tick()
    assert tracker.paused_calls[-1] is True
    assert p.offset == paused_offset
    assert p.timer.interval() == FPS_VOICE

    p.leaveEvent(QEvent(QEvent.Type.Leave))
    p._last = time.monotonic() - 0.05
    p.tick()
    assert tracker.paused_calls[-1] is False
    assert p.offset > paused_offset

    # 5. Tecla V emite voice_toggled y delega cuando hay tracker; en modo autónomo arranca VoiceMeter
    toggled: list[bool] = []
    p.voice_toggled.connect(lambda: toggled.append(bool(p.conf["voice"])))
    p.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_V, Qt.KeyboardModifier.NoModifier))
    assert toggled == [False]
    assert p.using_word_tracking() is False
    p.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_V, Qt.KeyboardModifier.NoModifier))
    assert toggled == [False, True]
    assert p.using_word_tracking() is True

    # 6. Pintado limpio sin errores con etiqueta de palabras (+ hover si aplica)
    keys_drawn: list[str] = []
    orig_t = p._t

    def spy_t(key: str, **kw: object) -> str:
        keys_drawn.append(key)
        return orig_t(key, **kw)

    monkeypatch.setattr(p, "_t", spy_t)
    assert not p.grab().isNull()
    assert "prompter.status_words" in keys_drawn
    assert "prompter.status_voice" not in keys_drawn
    keys_drawn.clear()
    p.conf["language"] = "en"
    p.hovering = True
    assert not p.grab().isNull()
    assert "prompter.status_words" in keys_drawn
    assert "prompter.status_hover" in keys_drawn
    p.hovering = False

    # 7. Cambio de fuente (relayout) actualiza _target_offset cuando hay palabra activa
    tracker.word_index = target_idx
    p._last = time.monotonic() - 0.05
    p.tick()
    old_target = p._target_offset
    p.change_font(6)
    assert p._target_offset == p.target_offset_for_word(target_idx)
    assert p._target_offset != old_target
    p.close()

    # 8. Sección final sin palabras posteriores busca el último índice hablado
    trailing_conf = load_conf()
    trailing_conf.update(voice=True, voice_mode="words", countdown=0)
    trailing_voice = VoiceMeter()
    trailing_voice.stream = object()
    trailing_tracker = _FakeWordTracker(active=True, word_index=-1)
    p_trailing = Prompter(trailing_conf, "Uno dos tres\n# Cierre sin texto", trailing_voice, tracker=trailing_tracker)
    p_trailing.jump_section(0)
    assert trailing_tracker.seeks[-1] == len(p_trailing.words) - 1 == 2
    p_trailing.close()

    standalone_conf = load_conf()
    standalone_conf.update(voice=False, countdown=0)
    standalone_voice = VoiceMeter()
    started: list[str] = []
    monkeypatch.setattr(standalone_voice, "start", lambda dev="": started.append(dev) or True)
    p_standalone = Prompter(standalone_conf, "Hola mundo", standalone_voice)
    standalone_toggled: list[bool] = []
    p_standalone.voice_toggled.connect(lambda: standalone_toggled.append(bool(p_standalone.conf["voice"])))
    p_standalone.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_V, Qt.KeyboardModifier.NoModifier))
    assert standalone_toggled == [True]
    assert started == [""]
    p_standalone.close()
    qapp.processEvents()


def test_prompter_word_tracking_handles_empty_and_heading_only_scripts(qapp, tmp_path, monkeypatch):
    from types import SimpleNamespace

    from PySide6.QtCore import QPoint

    from mirada.audio import VoiceMeter
    from mirada.config import load_conf
    from mirada.prompter import Prompter

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    for script in ("", "# Only heading\n\n# Two"):
        conf = load_conf()
        conf.update(voice=True, voice_mode="words", countdown=0)
        voice = VoiceMeter()
        voice.stream = object()
        tracker = _FakeWordTracker(active=True, word_index=-1)
        p = Prompter(conf, script, voice, tracker=tracker)
        assert p.words == []
        assert p.word_y == []
        assert p.target_offset_for_word(0) == 0.0
        assert p.target_offset_for_word(-1) == 0.0
        assert p.word_index_for_offset(0.0) == -1
        assert p.word_index_for_offset(100.0) == -1
        p.tick()
        p.restart()
        p.jump_section(0)
        p.handle_remote("fwd", -1)
        p.handle_remote("back", -1)
        p.wheelEvent(SimpleNamespace(angleDelta=lambda: QPoint(0, -120)))
        assert not p.grab().isNull()
        p.close()
    qapp.processEvents()


def test_prompter_word_tracking_key_v_resyncs_after_fixed_scroll(qapp, tmp_path, monkeypatch):
    import time

    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent

    from mirada.audio import VoiceMeter
    from mirada.config import load_conf
    from mirada.prompter import Prompter

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    conf = load_conf()
    conf.update(voice=True, voice_mode="words", countdown=0, speed=200, notch_height=120)
    voice = VoiceMeter()
    voice.stream = object()
    tracker = _FakeWordTracker(active=True, word_index=-1)
    script = "# Inicio\n" + ("Linea de texto con varias palabras para avanzar.\n" * 12)
    p = Prompter(conf, script, voice, tracker=tracker)

    def on_voice_toggled():
        tracker.active = bool(p.conf["voice"])
        if tracker.active:
            tracker.word_index = -1

    p.voice_toggled.connect(on_voice_toggled)

    # Avanza primero por palabras a una posición intermedia
    start_word = 15
    tracker.word_index = start_word
    for _ in range(40):
        p._last = time.monotonic() - 0.1
        p.tick()
    settled_offset = p.offset
    assert settled_offset > 0.0

    # Desactiva voz con V y deja avanzar a velocidad fija
    p.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_V, Qt.KeyboardModifier.NoModifier))
    assert p.conf["voice"] is False
    for _ in range(10):
        p._last = time.monotonic() - 0.1
        p.tick()
    scrolled_offset = p.offset
    assert scrolled_offset > settled_offset + 20.0
    expected_seek = p.word_index_for_offset(scrolled_offset)
    assert expected_seek > start_word

    # Reactiva voz con V: debe sincronizar _target_offset y llamar tracker.seek para el viewport actual
    seeks_before = len(tracker.seeks)
    p.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_V, Qt.KeyboardModifier.NoModifier))
    assert p.conf["voice"] is True
    assert p.using_word_tracking() is True
    assert len(tracker.seeks) == seeks_before + 1
    assert tracker.seeks[-1] == expected_seek
    assert p._target_offset == scrolled_offset

    # Los ticks siguientes no deben retroceder el offset
    for _ in range(5):
        p._last = time.monotonic() - 0.1
        p.tick()
        assert p.offset == scrolled_offset

    p.close()
    qapp.processEvents()


def test_words_mode_missing_model_falls_back_honestly_and_live_switches(qapp, tmp_path, monkeypatch):
    import time

    from mirada import app as app_mod

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    w = app_mod.MainWindow()
    w.conf.update(voice=True, voice_mode="words", speech_lang="en", language="en", countdown=0)
    w.editor.setPlainText("# Intro\n" + ("Palabra uno dos tres cuatro cinco.\n" * 8))

    voice_events: list[tuple[str, str]] = []

    def fake_voice_start(device=""):
        voice_events.append(("start", device))
        w.voice.stream = object()
        w.voice.error = ""
        return True

    def fake_voice_stop():
        voice_events.append(("stop", ""))
        w.voice.stream = None

    monkeypatch.setattr(w.voice, "start", fake_voice_start)
    monkeypatch.setattr(w.voice, "stop", fake_voice_stop)

    tracker_calls: list[tuple[str, object]] = []
    tracker_succeeds = False
    tracker_fail_code = "no_model"

    def fake_tracker_start(script_text: str, lang: str) -> bool:
        tracker_calls.append(("start", (script_text, lang)))
        if not tracker_succeeds:
            w.word_tracker.active = False
            w.word_tracker.lang = ""
            w.word_tracker.error_code = tracker_fail_code
            w.word_tracker.error = f"missing {lang}"
            return False
        w.word_tracker.active = True
        w.word_tracker.lang = lang
        w.word_tracker.error_code = ""
        w.word_tracker.error = ""
        return True

    def fake_tracker_stop():
        tracker_calls.append(("stop", None))
        w.word_tracker.active = False
        w.word_tracker.lang = ""

    def fake_tracker_seek(idx: int):
        tracker_calls.append(("seek", idx))
        w.word_tracker.word_index = idx

    def fake_tracker_shutdown():
        tracker_calls.append(("shutdown", None))
        w.word_tracker.active = False

    monkeypatch.setattr(w.word_tracker, "start", fake_tracker_start)
    monkeypatch.setattr(w.word_tracker, "stop", fake_tracker_stop)
    monkeypatch.setattr(w.word_tracker, "seek", fake_tracker_seek)
    monkeypatch.setattr(w.word_tracker, "shutdown", fake_tracker_shutdown)

    # 1. Con modelo ausente, inicia el micrófono pero cae limpiamente a volumen con mensaje honesto.
    w.start_prompter()
    assert voice_events == [("start", "")]
    assert w.voice._audio_sink is None
    assert w.prompter is not None
    assert w.prompter.using_word_tracking() is False
    assert "Word tracking unavailable" in w.status.currentMessage()
    w.stop_prompter()
    qapp.processEvents()

    # 2. Cuando word_tracker.start() tiene éxito, conecta el sumidero de audio y activa seguimiento.
    tracker_succeeds = True
    w.start_prompter()
    assert w.voice._audio_sink == w.word_tracker.push_audio
    assert w.prompter is not None
    assert w.prompter.using_word_tracking() is True

    # 3. Ajustes en vivo: words -> volume detiene el tracker y limpia el sumidero.
    monkeypatch.setattr(app_mod.SettingsDialog, "exec", lambda self: 1)

    def apply_changes(**changes):
        monkeypatch.setattr(app_mod.SettingsDialog, "apply", lambda self: self.conf.update(changes))
        w.open_settings()

    apply_changes(voice_mode="volume")
    assert w.word_tracker.active is False
    assert w.voice._audio_sink is None
    assert w.prompter.using_word_tracking() is False

    # Desplazar manualmente y volver a words -> debe arrancar tracker, conectar sumidero y hacer seek.
    w.prompter.offset = 120.0
    expected_seek = w.prompter.word_index_for_offset(w.prompter.offset)
    tracker_calls.clear()
    apply_changes(voice_mode="words")
    assert w.word_tracker.active is True
    assert w.voice._audio_sink == w.word_tracker.push_audio
    assert w.prompter.using_word_tracking() is True
    assert ("seek", expected_seek) in tracker_calls
    assert w.prompter._target_offset == w.prompter.offset
    assert w.prompter._last_word_idx == expected_seek

    # Editar ajustes no relacionados (p. ej. bg_opacity / font_size) NO debe hacer seek ni borrar _last_word_idx.
    advanced_idx = len(w.prompter.words) - 3
    assert advanced_idx > expected_seek
    w.word_tracker.word_index = advanced_idx
    w.prompter._last = time.monotonic() - 0.02
    w.prompter.tick()
    assert w.prompter._last_word_idx == advanced_idx
    tracker_calls.clear()
    apply_changes(bg_opacity=180, font_size=34)
    assert [c[0] for c in tracker_calls] == []
    assert w.prompter._last_word_idx == advanced_idx
    assert w.prompter._target_offset == w.prompter.target_offset_for_word(advanced_idx)

    # Cambio en vivo de idioma de voz (en -> es) reinicia word_tracker con el nuevo idioma.
    tracker_calls.clear()
    apply_changes(speech_lang="es")
    assert w.word_tracker.lang == "es"
    assert tracker_calls[0][0] == "start" and tracker_calls[0][1][1] == "es"

    # Tecla V en prompter delega a MainWindow._on_prompter_voice_toggled.
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent

    w.prompter.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_V, Qt.KeyboardModifier.NoModifier))
    assert w.conf["voice"] is False
    assert w.word_tracker.active is False
    assert w.voice._audio_sink is None

    tracker_calls.clear()
    w.prompter.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_V, Qt.KeyboardModifier.NoModifier))
    assert w.conf["voice"] is True
    assert w.word_tracker.active is True
    assert w.voice._audio_sink == w.word_tracker.push_audio
    assert [c[0] for c in tracker_calls].count("seek") == 1

    # Fallo de motor (no_engine) muestra el error localizado en status.words_fallback.
    tracker_succeeds = False
    tracker_fail_code = "no_engine"
    apply_changes(speech_lang="en")
    assert w.voice._audio_sink is None
    assert "sherpa-onnx" in w.status.currentMessage()

    # Fallo de micrófono en modo words limpia el sumidero, detiene el tracker y muestra status.no_mic.
    def fail_voice_start(device=""):
        w.voice.stream = None
        w.voice.error = "mic unplugged"
        return False

    monkeypatch.setattr(w.voice, "start", fail_voice_start)
    w.stop_prompter()
    qapp.processEvents()
    w.start_prompter()
    assert w.voice._audio_sink is None
    assert w.word_tracker.active is False
    assert "mic unplugged" in w.status.currentMessage()

    # Al cerrar prompter se detiene el tracker y se limpia el sumidero; al cerrar MainWindow llama shutdown().
    w.stop_prompter()
    qapp.processEvents()
    assert w.word_tracker.active is False
    assert w.voice._audio_sink is None

    w.close()
    assert ("shutdown", None) in tracker_calls


def test_settings_dialog_voice_mode_and_cancels_download_on_close(qapp, tmp_path, monkeypatch):
    import threading
    import time

    from mirada import settings as st
    from mirada.config import load_conf
    from mirada.speech_models import DownloadCancelled

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setattr(st, "AUDIO_OK", True)
    monkeypatch.setattr(st, "SPEECH_OK", True)

    installed: set[str] = set()
    monkeypatch.setattr(st, "is_model_installed", lambda lang: lang in installed)
    monkeypatch.setattr(st, "delete_model", lambda lang: installed.discard(lang))

    entered = threading.Event()
    finished = threading.Event()
    allow_finish = threading.Event()

    def fake_download(lang, on_progress=None, cancel=None):
        entered.set()
        if on_progress is not None:
            on_progress(50, 100)
        if allow_finish.is_set():
            installed.add(lang)
            finished.set()
            return tmp_path / lang
        cancel.wait(timeout=2.0)
        finished.set()
        if cancel.is_set():
            raise DownloadCancelled()
        installed.add(lang)
        return tmp_path / lang

    monkeypatch.setattr(st, "download_model", fake_download)

    conf = load_conf()
    conf.update(language="en", voice=True, voice_mode="volume", speech_lang="auto", sensitivity=64)
    d = st.SettingsDialog(conf)

    # 1. Cambiar a words deshabilita sensibilidad y calibración preservando el valor; volver a volume rehabilita.
    assert d.sens.isEnabled() is True
    assert d.calib_btn.isEnabled() is True
    d.voice_mode.setCurrentIndex(d.voice_mode.findData("words"))
    assert d.sens.isEnabled() is False
    assert d.calib_btn.isEnabled() is False
    assert d.sens.value() == 64

    d.voice_mode.setCurrentIndex(d.voice_mode.findData("volume"))
    assert d.sens.isEnabled() is True
    assert d.calib_btn.isEnabled() is True

    # Si había calibración activa al cambiar a words, se detiene limpiamente y no rehabilita calib_btn.
    monkeypatch.setattr(st.VoiceMeter, "start", lambda self, dev="": True)
    monkeypatch.setattr(st.VoiceMeter, "stop", lambda self: None)
    monkeypatch.setattr(st.QTimer, "singleShot", staticmethod(lambda ms, fn: None))
    d.start_calibration()
    assert d._calib_meter is not None
    d.voice_mode.setCurrentIndex(d.voice_mode.findData("words"))
    assert d._calib_meter is None
    d._calib_tick()
    assert d.calib_btn.isEnabled() is False

    # Con speech_lang="auto", cambiar language actualiza el modelo objetivo manteniendo _lang fijo.
    d.speech_lang.setCurrentIndex(d.speech_lang.findData("auto"))
    d.language.setCurrentIndex(d.language.findData("es"))
    assert "119 MB" in d.model_btn.text()
    assert d._lang == "en"
    d.language.setCurrentIndex(d.language.findData("en"))

    # 2. Aplicar voice_mode="words" y speech_lang="en" guarda ambas claves.
    d.voice_mode.setCurrentIndex(d.voice_mode.findData("words"))
    d.speech_lang.setCurrentIndex(d.speech_lang.findData("en"))
    d.apply()
    assert conf["voice_mode"] == "words"
    assert conf["speech_lang"] == "en"

    # 3. Clic en model_btn inicia descarga, emite progreso, deshabilita selectores de idioma y cancela al cerrar.
    d.model_btn.click()
    assert entered.wait(timeout=2.0)
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        qapp.processEvents()
        if "50 %" in d.model_status.text():
            break
        time.sleep(0.005)
    assert "50 %" in d.model_status.text()
    assert d.speech_lang.isEnabled() is False
    assert d.language.isEnabled() is False

    d.reject()
    assert d._dl_cancel.is_set()
    d.deleteLater()
    qapp.processEvents()
    assert finished.wait(timeout=2.0)
    qapp.processEvents()

    # 4. Cuando la descarga termina con éxito, model_btn permite eliminar el modelo instalado.
    entered.clear()
    finished.clear()
    allow_finish.set()
    d2 = st.SettingsDialog(conf)
    d2.model_btn.click()
    assert entered.wait(timeout=2.0)
    assert finished.wait(timeout=2.0)
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        qapp.processEvents()
        if "en" in installed and "Delete" in d2.model_btn.text():
            break
        time.sleep(0.005)
    assert "Installed" in d2.model_status.text()
    assert d2.model_btn.text() == "Delete"

    d2.model_btn.click()
    assert "en" not in installed
    assert "Not downloaded" in d2.model_status.text()
    assert "Download" in d2.model_btn.text()
    d2.close()

    # 5. Sin sherpa-onnx (SPEECH_OK=False), model_btn queda deshabilitado con estado honesto.
    monkeypatch.setattr(st, "SPEECH_OK", False)
    d3 = st.SettingsDialog(conf)
    assert d3.model_btn.isEnabled() is False
    assert "sherpa-onnx" in d3.model_status.text()
    d3.close()
    qapp.processEvents()


def test_calibration_cancel_and_restart_ignores_stale_singleshot(qapp, tmp_path, monkeypatch):
    from mirada import settings as st
    from mirada.config import load_conf

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(st, "AUDIO_OK", True)
    monkeypatch.setattr(st.VoiceMeter, "start", lambda self, dev="": True)
    monkeypatch.setattr(st.VoiceMeter, "stop", lambda self: None)

    scheduled: list = []
    monkeypatch.setattr(st.QTimer, "singleShot", staticmethod(lambda ms, fn: scheduled.append(fn)))

    conf = load_conf()
    conf.update(voice=True, voice_mode="volume")
    d = st.SettingsDialog(conf)

    d.start_calibration()
    assert len(scheduled) == 1
    left_after_start = d._calib_left

    # Cambiar a words cancela la calibración pendiente; volver a volume y reiniciar crea nueva generación
    d.voice_mode.setCurrentIndex(d.voice_mode.findData("words"))
    assert d._calib_meter is None
    d.voice_mode.setCurrentIndex(d.voice_mode.findData("volume"))
    d.start_calibration()
    assert len(scheduled) == 2
    assert d._calib_left == left_after_start

    # Disparar el timer obsoleto de la primera calibración no debe descontar ni re-programar
    scheduled[0]()
    assert d._calib_left == left_after_start
    assert len(scheduled) == 2

    # El timer activo sí avanza normalmente
    scheduled[1]()
    assert d._calib_left == left_after_start - 1
    assert len(scheduled) == 3

    # Al cerrar el diálogo, el timer pendiente también queda invalidado
    d.reject()
    scheduled[2]()
    assert len(scheduled) == 3
    qapp.processEvents()


def test_prompter_manual_jump_and_scroll_survive_relayout(qapp, tmp_path, monkeypatch):
    import time
    from types import SimpleNamespace

    from PySide6.QtCore import QPoint

    from mirada.audio import VoiceMeter
    from mirada.config import load_conf
    from mirada.prompter import Prompter

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    conf = load_conf()
    conf.update(voice=True, voice_mode="words", countdown=0, mode="notch", notch_height=140, camera_x_pct=50)
    voice = VoiceMeter()
    voice.stream = object()
    tracker = _FakeWordTracker(active=True, word_index=-1)
    script = (
        "# Uno\n"
        + ("Primera seccion con varias palabras largas para rellenar.\n" * 8)
        + "# Dos\n"
        + ("Segunda seccion donde debemos permanecer tras remaquetar.\n" * 8)
    )
    p = Prompter(conf, script, voice, tracker=tracker)
    p.jump_section(1)
    sec1_offset = p.offset
    sec1_seek = tracker.seeks[-1]
    assert sec1_offset > 100.0 and sec1_seek >= 0

    # Mover la cámara (relayout) no debe devolver el prompter hacia la sección anterior
    p.move_camera(1)
    assert p.offset == sec1_offset
    assert p._target_offset == sec1_offset
    for _ in range(5):
        p._last = time.monotonic() - 0.1
        p.tick()
    assert p.offset == sec1_offset

    # Cambiar el tamaño de fuente tras un salto manual mantiene la sección destino
    p.change_font(4)
    expected_after_font = max(0.0, p.section_y[1] - 4)
    assert p.offset == pytest.approx(expected_after_font)
    assert p._target_offset == p.offset
    p._last = time.monotonic() - 0.1
    p.tick()
    assert p.offset == pytest.approx(expected_after_font)

    # Desplazamiento manual con rueda tampoco retrocede tras relayout
    p.wheelEvent(SimpleNamespace(angleDelta=lambda: QPoint(0, -180)))
    scrolled_offset = p.offset
    p.move_camera(-1)
    assert p._target_offset == scrolled_offset
    p._last = time.monotonic() - 0.1
    p.tick()
    assert p.offset == scrolled_offset

    # Una vez que avanza una palabra hablada, relayout sí recalcula _target_offset para esa palabra
    spoken_idx = sec1_seek + 2
    tracker.word_index = spoken_idx
    p._last = time.monotonic() - 0.05
    p.tick()
    p.change_font(-4)
    assert p._target_offset == p.target_offset_for_word(spoken_idx)

    p.close()
    qapp.processEvents()


def test_prompter_word_y_handles_collapsed_spaces_tabs_and_emojis(qapp, tmp_path, monkeypatch):
    from mirada.audio import VoiceMeter
    from mirada.config import load_conf
    from mirada.prompter import Prompter

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    conf = load_conf()
    conf.update(voice=False, countdown=0, mode="floating", float_geometry=[20, 20, 320, 200], font_size=24)
    spaced_para = "  \t  ".join(f"espacio{i:02d}" for i in range(28))
    emoji_para = " ".join(f"😀🚀🎉 emoji{i:02d} 🔥" for i in range(18))
    p = Prompter(conf, f"{spaced_para}\n{emoji_para}\n", VoiceMeter())

    lay = p.doc.documentLayout()
    blocks: dict[int, tuple[float, object, str]] = {}
    blk = p.doc.begin()
    idx = 0
    while blk.isValid():
        blocks[idx] = (lay.blockBoundingRect(blk).top(), blk.layout(), blk.text())
        blk = blk.next()
        idx += 1

    # Cada word_y debe coincidir con la línea visual real que renderiza w.raw
    per_block_y: dict[int, set[float]] = {0: set(), 1: set()}
    for w, wy in zip(p.words, p.word_y, strict=True):
        top, blk_layout, blk_text = blocks[w.block_index]
        raw_u16 = blk_text.encode("utf-16-le")
        matched_lines = [
            top + blk_layout.lineAt(li).y()
            for li in range(blk_layout.lineCount())
            if w.raw in raw_u16[
                2 * blk_layout.lineAt(li).textStart():
                2 * (blk_layout.lineAt(li).textStart() + blk_layout.lineAt(li).textLength())
            ].decode("utf-16-le")
        ]
        assert matched_lines == [wy], f"word {w.raw!r} mapped to {wy}, rendered on {matched_lines}"
        per_block_y[w.block_index].add(wy)

    # Confirmar que ambos párrafos efectivamente se envolvieron en múltiples líneas
    assert len(per_block_y[0]) >= 3
    assert len(per_block_y[1]) >= 3

    p.close()
    qapp.processEvents()
