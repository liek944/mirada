"""Ventana principal (editor de guion) y punto de entrada."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtGui import QAction, QFont, QIcon, QKeySequence
from PySide6.QtWidgets import QApplication, QFileDialog, QMainWindow, QMessageBox, QPlainTextEdit, QStatusBar, QToolBar

from . import __version__
from .audio import AUDIO_OK, VoiceMeter
from .config import APP, load_conf, parse_sections, reading_minutes, save_conf, script_file
from .i18n import tr
from .prompter import Prompter
from .remote import RemoteBridge
from .settings import SettingsDialog
from .speech import WordTracker
from .speech_models import MODELS, resolve_speech_lang


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.conf = load_conf()
        self.voice = VoiceMeter()
        self.voice.set_sensitivity(self.conf["sensitivity"])
        self.word_tracker = WordTracker()
        self.prompter: Prompter | None = None
        self.path: Path | None = None
        self.remote = RemoteBridge()
        self.remote.command.connect(self.on_remote)
        self.remote_url = ""

        self.setWindowTitle(APP)
        self.resize(900, 640)
        self.editor = QPlainTextEdit()
        f = QFont("monospace")
        f.setStyleHint(QFont.StyleHint.Monospace)
        f.setPointSize(12)
        self.editor.setFont(f)
        try:
            self.editor.setPlainText(script_file().read_text(encoding="utf-8"))
        except Exception:
            self.editor.setPlainText(self._t("sample"))
        self.setCentralWidget(self.editor)

        self.toolbar = QToolBar(self._t("toolbar.main"))
        self.toolbar.setMovable(False)
        self.addToolBar(self.toolbar)
        self._actions: list[tuple[QAction, str]] = []

        def act(key, slot, shortcut=None):
            a = QAction(self._t(key), self)
            a.triggered.connect(slot)
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
            self.toolbar.addAction(a)
            self._actions.append((a, key))
            return a

        act("action.start", self.start_prompter, "Ctrl+Return")
        act("action.stop", self.stop_prompter, "Ctrl+.")
        self.toolbar.addSeparator()
        act("action.open", self.open_file, "Ctrl+O")
        act("action.save", self.save_file, "Ctrl+S")
        act("action.save_as", self.save_as)
        self.toolbar.addSeparator()
        act("action.settings", self.open_settings, "Ctrl+,")
        act("action.help", self.show_help, "F1")

        self._dirty = False
        self.status = QStatusBar()
        self.setStatusBar(self.status)
        self.editor.textChanged.connect(self._on_text_changed)

        self.autosave = QTimer(self)
        self.autosave.timeout.connect(self.save_internal)
        self.autosave.start(5000)

        self.state_timer = QTimer(self)
        self.state_timer.timeout.connect(self.push_state)
        self.state_timer.setInterval(500)

        self.apply_language()
        self.apply_remote()

    def _lang(self) -> str:
        return self.conf.get("language", "es")

    def _t(self, key: str, **kw: object) -> str:
        return tr(self._lang(), key, **kw)

    def apply_language(self, old_lang: str | None = None):
        lang = self._lang()
        self.toolbar.setWindowTitle(self._t("toolbar.main"))
        for action, key in self._actions:
            action.setText(self._t(key))
        self.editor.setPlaceholderText(self._t("editor.placeholder"))
        # Si el usuario aún tiene el guion de ejemplo sin editar, cambiarlo al nuevo idioma.
        if old_lang and old_lang != lang and self.editor.toPlainText().strip() == tr(old_lang, "sample").strip():
            self.editor.setPlainText(self._t("sample"))
        self.remote.lang = lang
        self.update_status()

    def _on_text_changed(self):
        self._dirty = True
        self.update_status()

    # ---------- archivos ----------
    def save_internal(self):
        if not self._dirty:
            return
        try:
            path = script_file()
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".md.tmp")
            tmp.write_text(self.editor.toPlainText(), encoding="utf-8")
            tmp.replace(path)
            self._dirty = False
        except OSError:
            pass

    def open_file(self):
        fn, _ = QFileDialog.getOpenFileName(self, self._t("file.open_title"), str(Path.home()),
                                            self._t("file.open_filter"))
        if not fn:
            return
        path = Path(fn)
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            msg = self._t("file.open_error", path=path, err=e)
            self.status.showMessage(msg, 8000)
            QMessageBox.warning(self, self._t("file.open_title"), msg)
            return
        self.path = path
        self.editor.setPlainText(text)
        self.setWindowTitle(f"{APP} — {self.path.name}")

    def save_file(self) -> bool:
        if self.path is None:
            return self.save_as()
        try:
            self.path.write_text(self.editor.toPlainText(), encoding="utf-8")
        except OSError as e:
            msg = self._t("file.save_error", path=self.path, err=e)
            self.status.showMessage(msg, 8000)
            QMessageBox.warning(self, self._t("file.save_title"), msg)
            return False
        self.status.showMessage(self._t("status.saved", path=self.path), 3000)
        return True

    def save_as(self) -> bool:
        fn, _ = QFileDialog.getSaveFileName(self, self._t("file.save_title"),
                                            str(Path.home() / self._t("file.save_default")),
                                            self._t("file.save_filter"))
        if not fn:
            return False
        old_path = self.path
        self.path = Path(fn)
        if not self.save_file():
            self.path = old_path
            return False
        self.setWindowTitle(f"{APP} — {self.path.name}")
        return True

    # ---------- prompter ----------
    def _configure_audio_tracking(
        self,
        script_text: str,
        *,
        prev_device: str | None = None,
        seek_word: int | None = None,
    ) -> None:
        if not self.conf["voice"]:
            self.voice.set_audio_sink(None)
            self.word_tracker.stop()
            self.voice.stop()
            return

        need_mic = self.voice.stream is None or (
            prev_device is not None and prev_device != self.conf["input_device"]
        )
        if need_mic and not self.voice.start(self.conf["input_device"]):
            self.voice.set_audio_sink(None)
            self.word_tracker.stop()
            self.status.showMessage(self._t("status.no_mic", err=self.voice.error), 8000)
            return

        if self.conf["voice_mode"] != "words":
            self.voice.set_audio_sink(None)
            self.word_tracker.stop()
            return

        lang = resolve_speech_lang(self.conf["speech_lang"], self._lang())
        if self.word_tracker.active and self.word_tracker.lang == lang:
            self.voice.set_audio_sink(self.word_tracker.push_audio)
            if seek_word is not None:
                self.word_tracker.seek(seek_word)
            return

        self.voice.set_audio_sink(None)
        if self.word_tracker.start(script_text, lang):
            self.voice.set_audio_sink(self.word_tracker.push_audio)
            if seek_word is not None:
                self.word_tracker.seek(seek_word)
            return

        code = self.word_tracker.error_code
        if code == "no_engine":
            err = self._t("settings.model_no_engine")
        elif code == "no_model":
            spec = MODELS.get(lang)
            err = self._t("settings.model_missing", name=spec.name if spec else lang)
        else:
            err = self.word_tracker.error or code or "error"
        self.status.showMessage(self._t("status.words_fallback", err=err), 8000)

    def start_prompter(self):
        self.stop_prompter()
        self.save_internal()
        self.voice.set_sensitivity(self.conf["sensitivity"])
        script_text = self.editor.toPlainText()
        self._configure_audio_tracking(script_text)
        self.prompter = Prompter(self.conf, script_text, self.voice, tracker=self.word_tracker)
        self.prompter.voice_toggled.connect(self._on_prompter_voice_toggled)
        self.prompter.closed.connect(self.on_prompter_closed)
        self.prompter.show()
        self.prompter.raise_()
        self.prompter.activateWindow()
        self.prompter.setFocus()

    def _on_prompter_voice_toggled(self):
        if self.prompter is None:
            return
        seek_word = self.prompter.word_index_for_offset(self.prompter.offset)
        self._configure_audio_tracking(
            self.prompter.text,
            prev_device=self.conf["input_device"],
            seek_word=seek_word,
        )

    def stop_prompter(self):
        if self.prompter is not None:
            self.prompter.close()

    def on_prompter_closed(self):
        self.prompter = None
        self.voice.set_audio_sink(None)
        self.word_tracker.stop()
        self.voice.stop()
        save_conf(self.conf)

    # ---------- remoto ----------
    def apply_remote(self):
        if self.conf["remote"]:
            self.remote_url = self.remote.start(
                int(self.conf["remote_port"]), self.conf["remote_token"], lang=self._lang()
            )
            if self.remote.server is not None:
                self.push_state()
                self.state_timer.start(500)
            else:
                self.remote_url = ""
                self.state_timer.stop()
        else:
            self.state_timer.stop()
            self.remote.stop()
            self.remote_url = ""
        self.update_status()

    def on_remote(self, cmd: str, i: int):
        if self.prompter is None:
            if cmd in ("toggle", "restart"):
                self.start_prompter()
            return
        self.prompter.handle_remote(cmd, i)

    def push_state(self):
        p = self.prompter
        self.remote.state = {
            "open": p is not None,
            "paused": bool(p.paused) if p else True,
            "speed": int(self.conf["speed"]),
            "sections": [n for n, _ in parse_sections(self.editor.toPlainText(), self._lang())],
        }

    # ---------- ajustes / ayuda ----------
    def open_settings(self):
        old_lang = self._lang()
        d = SettingsDialog(self.conf, self)
        if d.exec():
            old_device = self.conf["input_device"]
            d.apply()
            save_conf(self.conf)
            self.voice.set_sensitivity(self.conf["sensitivity"])
            self.apply_language(old_lang)
            self.apply_remote()
            if self.prompter is not None:
                self.prompter.sections = parse_sections(self.prompter.text, self._lang())
                self.prompter.build_doc()
                self.prompter.apply_mode()
                new_lang = resolve_speech_lang(self.conf["speech_lang"], self._lang())
                already_tracking_same = (
                    self.conf["voice"]
                    and self.conf["voice_mode"] == "words"
                    and self.word_tracker.active
                    and self.word_tracker.lang == new_lang
                )
                if already_tracking_same:
                    self._configure_audio_tracking(
                        self.prompter.text,
                        prev_device=old_device,
                        seek_word=None,
                    )
                else:
                    seek_word = self.prompter.word_index_for_offset(self.prompter.offset)
                    self._configure_audio_tracking(
                        self.prompter.text,
                        prev_device=old_device,
                        seek_word=seek_word,
                    )
                    self.prompter._target_offset = self.prompter.offset
                    self.prompter._last_word_idx = seek_word
                self.prompter.wake()

    def show_help(self):
        txt = f"{APP} {__version__}\n\n{self._t('help.body')}"
        if self.remote_url:
            txt += self._t("help.remote", url=self.remote_url)
        elif self.remote.error:
            txt += self._t("help.remote_error", err=self.remote.error)
        QMessageBox.information(self, self._t("help.title"), txt)

    def update_status(self):
        n = len(parse_sections(self.editor.toPlainText(), self._lang()))
        words = len(self.editor.toPlainText().split())
        mins = reading_minutes(self.editor.toPlainText())
        msg = self._t("status.summary", words=words, mins=mins, n=n)
        if self.remote_url:
            msg += self._t("status.remote", url=self.remote_url)
        elif self.remote.error:
            msg += self._t("status.remote_error", err=self.remote.error)
        if not AUDIO_OK:
            msg += self._t("status.no_audio")
        self.status.showMessage(msg)

    def closeEvent(self, e):
        self.save_internal()
        self.stop_prompter()
        self.state_timer.stop()
        self.remote.stop()
        self.voice.set_audio_sink(None)
        self.word_tracker.shutdown()
        save_conf(self.conf)
        super().closeEvent(e)


def app_icon() -> QIcon:
    bundled = Path(__file__).with_name("mirada.svg")
    icon = QIcon.fromTheme("mirada")
    if icon.isNull() and bundled.exists():
        icon = QIcon(str(bundled))
    return icon if not icon.isNull() else QIcon.fromTheme("accessories-text-editor")


def setup_platform() -> None:
    """En Wayland, Qt no puede posicionar ventanas ni mantenerlas encima;
    XWayland (xcb) sí, así que se usa por defecto."""
    if (os.environ.get("WAYLAND_DISPLAY") and "QT_QPA_PLATFORM" not in os.environ
            and os.environ.get("MIRADA_WAYLAND") != "1"):
        os.environ["QT_QPA_PLATFORM"] = "xcb"


def main():
    if "--version" in sys.argv:
        print(f"mirada {__version__}")
        return
    if "--help" in sys.argv or "-h" in sys.argv:
        print(tr(load_conf()["language"], "cli.usage"))
        return
    setup_platform()
    app = QApplication(sys.argv)
    app.setApplicationName(APP)
    app.setDesktopFileName("mirada")
    app.setApplicationVersion(__version__)
    app.setWindowIcon(app_icon())
    w = MainWindow()
    w.show()
    if "--start" in sys.argv:
        QTimer.singleShot(300, w.start_prompter)
    sys.exit(app.exec())

