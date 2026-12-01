"""Diálogo de ajustes."""
from __future__ import annotations

import threading

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QSpinBox,
)

from .audio import AUDIO_OK, CALIBRATION_SECONDS, VoiceMeter, calibrate, input_devices
from .config import RANGES, SPEECH_LANGS, VOICE_MODES
from .geometry import CAMERA_PRESETS, top_panel_height
from .i18n import LANGUAGES, tr
from .prompter import rect_tuple, target_screen
from .speech import SPEECH_OK
from .speech_models import (
    MODELS,
    DownloadCancelled,
    delete_model,
    download_model,
    is_model_installed,
    resolve_speech_lang,
)


def screen_label(s, lang: str = "es") -> str:
    g = s.geometry()
    model = " ".join(x for x in (s.manufacturer(), s.model()) if x).strip()
    extra = f" — {model}" if model else ""
    primary = tr(lang, "settings.screen_primary") if s is QGuiApplication.primaryScreen() else ""
    return f"{s.name()}{extra} · {g.width()}×{g.height()}{primary}"


class SettingsDialog(QDialog):
    _dl_progress = Signal(int, int)
    _dl_done = Signal(bool, str)

    def __init__(self, conf: dict, parent=None):
        super().__init__(parent)
        self.conf = conf
        self._lang = conf.get("language", "es")  # idioma fijo durante el diálogo; aplica al aceptar
        self._dl_cancel = threading.Event()
        self._dl_thread: threading.Thread | None = None
        self._dl_lang = ""
        self._downloading = False
        self._dl_progress.connect(self._on_dl_progress)
        self._dl_done.connect(self._on_dl_done)
        self.setWindowTitle(self._t("settings.title"))
        f = QFormLayout(self)

        self.language = QComboBox()
        for code, label in LANGUAGES:
            self.language.addItem(label, code)
        self.language.setCurrentIndex(max(0, self.language.findData(self._lang)))
        f.addRow(self._t("settings.language"), self.language)

        self.mode = QComboBox()
        self.mode.addItem(self._t("settings.mode_notch"), "notch")
        self.mode.addItem(self._t("settings.mode_floating"), "floating")
        self.mode.setCurrentIndex(0 if conf["mode"] == "notch" else 1)
        f.addRow(self._t("settings.mode"), self.mode)

        # --- pantalla ---
        self.screen_box = QComboBox()
        self.screen_box.addItem(self._t("settings.screen_auto"), "")
        for s in QGuiApplication.screens():
            self.screen_box.addItem(screen_label(s, self._lang), s.name())
        idx = self.screen_box.findData(conf["screen"])
        if idx < 0 and conf["screen"]:
            self.screen_box.addItem(self._t("settings.screen_disconnected", name=conf["screen"]), conf["screen"])
            idx = self.screen_box.count() - 1
        self.screen_box.setCurrentIndex(max(0, idx))
        self.screen_box.currentIndexChanged.connect(self.update_panel_hint)
        f.addRow(self._t("settings.screen"), self.screen_box)

        # --- posición de la cámara ---
        self.cam_preset = QComboBox()
        for label_key, key in (("settings.cam_center", "center"), ("settings.cam_left", "left"),
                               ("settings.cam_right", "right"), ("settings.cam_custom", "custom")):
            self.cam_preset.addItem(self._t(label_key), key)
        self.cam_pct = QSpinBox(); self.cam_pct.setRange(0, 100); self.cam_pct.setSuffix(" %")
        self.cam_pct.setValue(conf["camera_x_pct"])
        self.cam_pct.setToolTip(self._t("settings.cam_tooltip"))
        self._sync_preset(conf["camera_x_pct"])
        self.cam_preset.activated.connect(self._preset_chosen)
        self.cam_pct.valueChanged.connect(self._sync_preset)
        row = QHBoxLayout(); row.addWidget(self.cam_preset); row.addWidget(self.cam_pct)
        f.addRow(self._t("settings.camera"), row)

        # --- panel superior ---
        self.panel = QComboBox()
        self.panel.addItem(self._t("settings.panel_below"), "below")
        self.panel.addItem(self._t("settings.panel_over"), "over")
        self.panel.setCurrentIndex(max(0, self.panel.findData(conf["panel_mode"])))
        self.panel_hint = QLabel()
        self.panel_hint.setStyleSheet("color: gray")
        f.addRow(self._t("settings.panel"), self.panel)
        f.addRow("", self.panel_hint)
        self.update_panel_hint()

        # --- tamaño ---
        self.nw = QSpinBox(); self.nw.setRange(15, 100); self.nw.setSuffix(self._t("settings.notch_w_suffix"))
        self.nw.setValue(conf["notch_width_pct"])
        self.nh = QSpinBox()
        self.nh.setRange(*RANGES["notch_height"])
        self.nh.setSuffix(self._t("settings.notch_h_suffix"))
        self.nh.setValue(conf["notch_height"])
        row = QHBoxLayout(); row.addWidget(self.nw); row.addWidget(self.nh)
        f.addRow(self._t("settings.notch_size"), row)

        self.font = QSpinBox(); self.font.setRange(10, 90); self.font.setValue(conf["font_size"])
        f.addRow(self._t("settings.font_size"), self.font)

        self.text_color = conf["text_color"]
        self.btn_color = QPushButton(self.text_color)
        self.btn_color.clicked.connect(self.pick_color)
        f.addRow(self._t("settings.text_color"), self.btn_color)

        self.opacity = QSlider(Qt.Orientation.Horizontal); self.opacity.setRange(80, 255)
        self.opacity.setValue(conf["bg_opacity"])
        f.addRow(self._t("settings.bg_opacity"), self.opacity)

        self.speed = QSpinBox(); self.speed.setRange(5, 300); self.speed.setValue(conf["speed"])
        self.speed.setSuffix(" px/s")
        f.addRow(self._t("settings.speed"), self.speed)

        self.voice = QCheckBox(self._t("settings.voice_check"))
        self.voice.setChecked(conf["voice"])
        if not AUDIO_OK:
            self.voice.setText(self._t("settings.voice_unavail"))
            self.voice.setEnabled(False)
        f.addRow(self._t("settings.voice"), self.voice)

        self.voice_mode = QComboBox()
        for mode in VOICE_MODES:
            self.voice_mode.addItem(self._t(f"settings.voice_mode_{mode}"), mode)
        idx = self.voice_mode.findData(conf.get("voice_mode", "volume"))
        self.voice_mode.setCurrentIndex(max(0, idx))
        f.addRow(self._t("settings.voice_mode"), self.voice_mode)

        self.speech_lang = QComboBox()
        self.speech_lang.addItem(self._t("settings.speech_lang_auto"), "auto")
        for code, label in LANGUAGES:
            if code in SPEECH_LANGS:
                self.speech_lang.addItem(label, code)
        idx = self.speech_lang.findData(conf.get("speech_lang", "auto"))
        self.speech_lang.setCurrentIndex(max(0, idx))
        f.addRow(self._t("settings.speech_lang"), self.speech_lang)

        self.model_status = QLabel()
        self.model_status.setStyleSheet("color: gray")
        self.model_status.setWordWrap(True)
        self.model_btn = QPushButton()
        self.model_btn.clicked.connect(self._toggle_model_action)
        row = QHBoxLayout(); row.addWidget(self.model_status, 1); row.addWidget(self.model_btn)
        f.addRow(self._t("settings.model"), row)

        self.sens = QSlider(Qt.Orientation.Horizontal); self.sens.setRange(0, 100)
        self.sens.setValue(conf["sensitivity"])
        self.calib_btn = QPushButton(self._t("settings.calib_btn"))
        self.calib_btn.setToolTip(self._t("settings.calib_tooltip"))
        self.calib_btn.clicked.connect(self.start_calibration)
        self.calib_btn.setEnabled(AUDIO_OK)
        row = QHBoxLayout(); row.addWidget(self.sens, 1); row.addWidget(self.calib_btn)
        f.addRow(self._t("settings.sensitivity"), row)
        self.calib_msg = QLabel()
        self.calib_msg.setStyleSheet("color: gray")
        self.calib_msg.setWordWrap(True)
        self.calib_msg.hide()
        f.addRow("", self.calib_msg)
        self._calib_meter: VoiceMeter | None = None
        self._calib_left = 0
        self._calib_gen = 0

        self.voice.toggled.connect(self._update_voice_controls)
        self.voice_mode.currentIndexChanged.connect(self._update_voice_controls)
        self.speech_lang.currentIndexChanged.connect(self._update_voice_controls)
        self.language.currentIndexChanged.connect(self._update_voice_controls)
        self._update_voice_controls()

        self.device = QComboBox()
        self.device.addItem(self._t("settings.mic_default"), "")
        for i, name in input_devices():
            self.device.addItem(f"{i}: {name}", str(i))
        idx = self.device.findData(conf["input_device"])
        self.device.setCurrentIndex(max(0, idx))
        f.addRow(self._t("settings.mic"), self.device)

        self.countdown = QSpinBox(); self.countdown.setRange(0, 10); self.countdown.setValue(conf["countdown"])
        self.countdown.setSuffix(" s")
        f.addRow(self._t("settings.countdown"), self.countdown)

        self.hover = QCheckBox(self._t("settings.hover")); self.hover.setChecked(conf["hover_pause"])
        f.addRow("", self.hover)
        self.mirror = QCheckBox(self._t("settings.mirror")); self.mirror.setChecked(conf["mirror"])
        f.addRow("", self.mirror)

        self.remote = QCheckBox(self._t("settings.remote_check"))
        self.remote.setChecked(conf["remote"])
        f.addRow(self._t("settings.remote"), self.remote)
        self.port = QSpinBox(); self.port.setRange(1024, 65535); self.port.setValue(conf["remote_port"])
        f.addRow(self._t("settings.port"), self.port)

        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText(self._t("btn.ok"))
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText(self._t("btn.cancel"))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def _t(self, key: str, **kw: object) -> str:
        return tr(self._lang, key, **kw)

    def _sync_preset(self, pct: int):
        key = next((k for k, v in CAMERA_PRESETS.items() if v == pct), "custom")
        self.cam_preset.setCurrentIndex(self.cam_preset.findData(key))

    def _preset_chosen(self, _i: int):
        key = self.cam_preset.currentData()
        if key in CAMERA_PRESETS:
            self.cam_pct.setValue(CAMERA_PRESETS[key])

    def update_panel_hint(self, *_):
        s = target_screen({"screen": self.screen_box.currentData()})
        if s is None:
            self.panel_hint.clear()
            return
        h = top_panel_height(rect_tuple(s.geometry()), rect_tuple(s.availableGeometry()))
        self.panel_hint.setText(self._t("settings.panel_detected", h=h) if h else self._t("settings.panel_none"))

    # ---------- calibración ----------
    def start_calibration(self):
        meter = VoiceMeter()
        if not meter.start(self.device.currentData() or ""):
            self.show_calib(self._t("settings.calib_err", err=meter.error))
            return
        self._calib_gen += 1
        self._calib_meter = meter
        meter.begin_capture()
        self._calib_left = int(CALIBRATION_SECONDS)
        self.calib_btn.setEnabled(False)
        self.show_calib(self._t("settings.calib_silence"))
        self._calib_tick(self._calib_gen)

    def _calib_tick(self, gen: int | None = None):
        if self._calib_meter is None or (gen is not None and gen != self._calib_gen):
            return
        if self._calib_left > 0:
            self.calib_btn.setText(self._t("settings.calib_measuring", left=self._calib_left))
            self._calib_left -= 1
            tick_gen = self._calib_gen if gen is None else gen
            QTimer.singleShot(1000, lambda g=tick_gen: self._calib_tick(g))
            return
        meter, self._calib_meter = self._calib_meter, None
        levels = meter.end_capture()
        meter.stop()
        self.calib_btn.setText(self._t("settings.calib_btn"))
        self._update_voice_controls()
        if not levels:
            self.show_calib(self._t("settings.calib_no_audio"))
            return
        sens, noise, too_noisy = calibrate(levels)
        self.sens.setValue(sens)
        if too_noisy:
            self.show_calib(self._t("settings.calib_noisy"))
        else:
            self.show_calib(self._t("settings.calib_done", noise=round(noise * 100), sens=sens))

    def show_calib(self, msg: str):
        self.calib_msg.setText(msg)
        self.calib_msg.show()

    # ---------- voz y modelos ----------
    def _target_speech_lang(self) -> str:
        return resolve_speech_lang(self.speech_lang.currentData() or "auto", self.language.currentData() or self._lang)

    def _update_voice_controls(self, *_):
        voice_on = self.voice.isChecked() and AUDIO_OK
        vol_active = voice_on and self.voice_mode.currentData() == "volume"
        if not vol_active and self._calib_meter is not None:
            self._calib_gen += 1
            self._calib_meter.stop()
            self._calib_meter = None
            self.calib_btn.setText(self._t("settings.calib_btn"))
            self.calib_msg.hide()
        self.sens.setEnabled(vol_active)
        self.calib_btn.setEnabled(vol_active and self._calib_meter is None)

        self.speech_lang.setEnabled(not self._downloading)
        self.language.setEnabled(not self._downloading)

        lang = self._dl_lang if self._downloading and self._dl_lang else self._target_speech_lang()
        spec = MODELS.get(lang)
        size_mb = spec.size_mb if spec is not None else 0
        name = spec.name if spec is not None else lang

        if not SPEECH_OK:
            self.model_status.setText(self._t("settings.model_no_engine"))
            self.model_btn.setText(self._t("settings.model_download", size=size_mb))
            self.model_btn.setEnabled(False)
        elif self._downloading:
            self.model_btn.setText(self._t("settings.model_cancel"))
            self.model_btn.setEnabled(not self._dl_cancel.is_set())
        elif is_model_installed(lang):
            self.model_status.setText(self._t("settings.model_ready", name=name))
            self.model_btn.setText(self._t("settings.model_delete"))
            self.model_btn.setEnabled(True)
        else:
            self.model_status.setText(self._t("settings.model_missing", name=name))
            self.model_btn.setText(self._t("settings.model_download", size=size_mb))
            self.model_btn.setEnabled(True)

    def _toggle_model_action(self):
        if self._downloading:
            self._dl_cancel.set()
            self.model_btn.setEnabled(False)
            return
        if not SPEECH_OK:
            return
        lang = self._target_speech_lang()
        if is_model_installed(lang):
            try:
                delete_model(lang)
            except OSError as e:
                self._update_voice_controls()
                self.model_status.setText(self._t("settings.model_error", err=e))
                return
            self._update_voice_controls()
            return

        cancel = threading.Event()
        self._dl_cancel = cancel
        self._dl_lang = lang
        self._downloading = True
        self._update_voice_controls()
        self.model_status.setText(self._t("settings.model_downloading", progress="0 %"))
        t = threading.Thread(
            target=self._run_download,
            args=(lang, cancel),
            daemon=True,
            name="mirada-model-download",
        )
        self._dl_thread = t
        t.start()

    def _run_download(self, lang: str, cancel: threading.Event) -> None:
        def on_progress(downloaded: int, total: int) -> None:
            if cancel.is_set():
                return
            try:
                self._dl_progress.emit(int(downloaded), int(total))
            except RuntimeError:
                pass

        ok = False
        err = ""
        try:
            download_model(lang, on_progress=on_progress, cancel=cancel)
            ok = True
        except DownloadCancelled:
            cancel.set()
        except Exception as e:
            err = str(e) or type(e).__name__
        try:
            self._dl_done.emit(ok, err)
        except RuntimeError:
            pass

    def _on_dl_progress(self, downloaded: int, total: int) -> None:
        if not self._downloading or self._dl_cancel.is_set():
            return
        if total > 0:
            progress = f"{min(100, int(downloaded * 100 / total))} %"
        else:
            progress = f"{downloaded / (1024 * 1024):.1f} MB"
        self.model_status.setText(self._t("settings.model_downloading", progress=progress))

    def _on_dl_done(self, ok: bool, err: str) -> None:
        cancelled = self._dl_cancel.is_set()
        self._downloading = False
        self._dl_thread = None
        self._dl_lang = ""
        self._update_voice_controls()
        if not ok:
            if cancelled or not err:
                self.model_status.setText(self._t("settings.model_cancelled"))
            else:
                self.model_status.setText(self._t("settings.model_error", err=err))

    def done(self, r):
        self._calib_gen += 1
        if self._calib_meter is not None:
            self._calib_meter.stop()
            self._calib_meter = None
        if self._downloading:
            self._dl_cancel.set()
            self._downloading = False
        for sig, slot in (
            (self._dl_progress, self._on_dl_progress),
            (self._dl_done, self._on_dl_done),
        ):
            try:
                sig.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        super().done(r)

    def pick_color(self):
        col = QColorDialog.getColor(QColor(self.text_color), self)
        if col.isValid():
            self.text_color = col.name()
            self.btn_color.setText(self.text_color)

    def apply(self):
        c = self.conf
        c["language"] = self.language.currentData()
        c["mode"] = self.mode.currentData()
        c["notch_width_pct"] = self.nw.value()
        c["screen"] = self.screen_box.currentData()
        c["camera_x_pct"] = self.cam_pct.value()
        c["panel_mode"] = self.panel.currentData()
        c["notch_height"] = self.nh.value()
        c["font_size"] = self.font.value()
        c["text_color"] = self.text_color
        c["bg_opacity"] = self.opacity.value()
        c["speed"] = self.speed.value()
        c["voice"] = self.voice.isChecked()
        c["voice_mode"] = self.voice_mode.currentData()
        c["speech_lang"] = self.speech_lang.currentData()
        c["sensitivity"] = self.sens.value()
        c["input_device"] = self.device.currentData()
        c["countdown"] = self.countdown.value()
        c["hover_pause"] = self.hover.isChecked()
        c["mirror"] = self.mirror.isChecked()
        c["remote"] = self.remote.isChecked()
        c["remote_port"] = self.port.value()
