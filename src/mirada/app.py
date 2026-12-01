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

HELP = tr("es", "help.body")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.conf = load_conf()
        self.voice = VoiceMeter()
        self.voice.set_sensitivity(self.conf["sensitivity"])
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

        self.status = QStatusBar()
        self.setStatusBar(self.status)
        self.editor.textChanged.connect(self.update_status)
        self.apply_language()
        self.apply_remote()

        self.autosave = QTimer(self)
        self.autosave.timeout.connect(self.save_internal)
        self.autosave.start(5000)

        self.state_timer = QTimer(self)
        self.state_timer.timeout.connect(self.push_state)
        self.state_timer.start(500)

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

    # ---------- archivos ----------
    def save_internal(self):
        try:
            path = script_file()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(self.editor.toPlainText(), encoding="utf-8")
        except OSError:
            pass

    def open_file(self):
        fn, _ = QFileDialog.getOpenFileName(self, self._t("file.open_title"), str(Path.home()),
                                            self._t("file.open_filter"))
        if fn:
            self.path = Path(fn)
            self.editor.setPlainText(self.path.read_text(encoding="utf-8", errors="replace"))
            self.setWindowTitle(f"{APP} — {self.path.name}")

    def save_file(self):
        if self.path is None:
            return self.save_as()
        self.path.write_text(self.editor.toPlainText(), encoding="utf-8")
        self.status.showMessage(self._t("status.saved", path=self.path), 3000)

    def save_as(self):
        fn, _ = QFileDialog.getSaveFileName(self, self._t("file.save_title"),
                                            str(Path.home() / self._t("file.save_default")),
                                            self._t("file.save_filter"))
        if fn:
            self.path = Path(fn)
            self.save_file()
            self.setWindowTitle(f"{APP} — {self.path.name}")

    # ---------- prompter ----------
    def start_prompter(self):
        self.stop_prompter()
        self.save_internal()
        self.voice.set_sensitivity(self.conf["sensitivity"])
        if self.conf["voice"]:
            if not self.voice.start(self.conf["input_device"]):
                self.status.showMessage(self._t("status.no_mic", err=self.voice.error), 8000)
        self.prompter = Prompter(self.conf, self.editor.toPlainText(), self.voice)
        self.prompter.closed.connect(self.on_prompter_closed)
        self.prompter.show()
        self.prompter.raise_()
        self.prompter.activateWindow()
        self.prompter.setFocus()

    def stop_prompter(self):
        if self.prompter is not None:
            self.prompter.close()

    def on_prompter_closed(self):
        self.prompter = None
        self.voice.stop()
        save_conf(self.conf)

    # ---------- remoto ----------
    def apply_remote(self):
        if self.conf["remote"]:
            self.remote_url = self.remote.start(
                int(self.conf["remote_port"]), self.conf["remote_token"], lang=self._lang()
            )
        else:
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
            d.apply()
            save_conf(self.conf)
            self.voice.set_sensitivity(self.conf["sensitivity"])
            self.apply_language(old_lang)
            self.apply_remote()
            if self.prompter is not None:
                self.prompter.sections = parse_sections(self.prompter.text, self._lang())
                self.prompter.build_doc()
                self.prompter.apply_mode()

    def show_help(self):
        txt = f"{APP} {__version__}\n\n{self._t('help.body')}"
        if self.remote_url:
            txt += self._t("help.remote", url=self.remote_url)
        QMessageBox.information(self, self._t("help.title"), txt)

    def update_status(self):
        n = len(parse_sections(self.editor.toPlainText(), self._lang()))
        words = len(self.editor.toPlainText().split())
        mins = reading_minutes(self.editor.toPlainText())
        msg = self._t("status.summary", words=words, mins=mins, n=n)
        if self.remote_url:
            msg += self._t("status.remote", url=self.remote_url)
        if not AUDIO_OK:
            msg += self._t("status.no_audio")
        self.status.showMessage(msg)

    def closeEvent(self, e):
        self.save_internal()
        self.stop_prompter()
        self.remote.stop()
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

