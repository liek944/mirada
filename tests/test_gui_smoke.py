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
