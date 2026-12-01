# Mirada — Agent Rules

## Before any task

Read [SPEC.md](SPEC.md) in full. If it conflicts with my chat
message, the file wins — flag the conflict and stop.

## Hard rules

- Implement exactly one active milestone per session and stop at its boundary (Round 1 `I18N-01`, `HARDEN-01` through `HARDEN-04`, and Round 2 `SPEECH-01` through `SPEECH-02` are completed in [SPEC.md](SPEC.md)).
- No library outside the approved stack without asking (Python 3.10+, `PySide6-Essentials>=6.6`, `numpy>=1.24`, `sounddevice>=0.4.6`; optional runtime extra `speech`: `sherpa-onnx>=1.12`; dev tools `pytest>=8`, `ruff>=0.6`; packaging via `hatchling>=1.24`, `uv`, `dpkg-deb`, `appimagetool`, `shellcheck`, `desktop-file-utils`, `appstream`).
- Virtual Environment, Lint & Test Execution: Run tests headless with `QT_QPA_PLATFORM=offscreen pytest -v` (using the project `.venv` when created, or `PYTHONPATH="src:$HOME/.local/share/mirada/venv/lib/python3.14/site-packages"` if using the `install.sh` environment) plus pure-Python `PYTHONPATH="src" pytest -v`, and lint with `ruff check .` (target `py310`, max line length 120). Maintain zero regressions across all 8 test suites in `tests/` (`90/90` tests passing under offscreen Qt; `61 passed, 2 skipped` without PySide6/sounddevice).
- Qt-Free Core Logic Boundary: Keep non-UI business logic strictly free of `PySide6` imports inside `src/mirada/config.py`, `src/mirada/audio.py`, `src/mirada/geometry.py`, `src/mirada/i18n.py`, `src/mirada/aligner.py`, `src/mirada/speech_models.py`, and `src/mirada/speech.py`, covered by direct unit tests.
- Configuration & Persistence Safety: Validate and clamp every user setting inside `config.sanitize()` (including `#RRGGBB` hex colors for `text_color` / `accent_color` and enum validation for `voice_mode` / `speech_lang`), persist `config.json` and `guion.md` atomically via temp-file `replace()`, restrict `config.json` permissions to `0600` (contains `remote_token`), and never throw unhandled `OSError`s out of Qt file open/save slots.
- Prompter Rendering & Qt Signal Lifecycle: Escape and validate any dynamic strings interpolated into `QTextDocument.setHtml()`. Never connect long-lived `QGuiApplication` / `QScreen` signals to undisconnected Python lambdas on `WA_DeleteOnClose` widgets (`Prompter`), and always guard `target_screen()` against `None` when no screen is available. In word-tracking mode, map `word_y` against collapsed `QTextBlock.text()` UTF-16 positions (not raw `line.strip()` Python character offsets) and distinguish manual scroll/jump targets from active spoken-word following during `relayout()`.
- Wayland / X11 & Multi-Monitor Geometry Invariants: Preserve `setup_platform()` defaulting to `QT_QPA_PLATFORM=xcb` under Wayland unless `MIRADA_WAYLAND=1` or `QT_QPA_PLATFORM` is already set. Preserve `notch_rect()` percentage-width scaling, panel-aware top offset (`below` vs `over`), camera-position clamping, and `fit_floating()` off-screen recovery.
- Voice Tracking & Audio Thread Safety: `VoiceMeter._cb()` executes on the PortAudio callback thread — never block in the callback, never run ONNX/STT inference on the callback thread (forward frames only via a lock-free snapshot + non-blocking bounded queue `put_nowait`, dropping on full), and never race unsafely with the Qt thread over `_samples` (`begin_capture()` / `end_capture()`). Never rescan unchanged ASR partials or previously checked unmatched utterance prefixes while holding `WordTracker._state_lock`. Always degrade gracefully to volume or fixed-speed scrolling when PortAudio, a microphone (`AUDIO_OK = False`), `sherpa-onnx` (`SPEECH_OK = False`), or a speech model is absent, surfacing honest UI status. Never silently alter `HOLD_SECONDS`, `threshold_for()`, or P90 `calibrate()` behavior outside milestone scope.
- Speech Model Download Security: On-demand speech models stored under `~/.local/share/mirada/models/` (`$XDG_DATA_HOME/mirada/models/`) must download strictly over HTTPS, verify pinned SHA-256 digests before extraction, reject absolute paths, `..` traversal, symlinks, hardlinks, and special files during tar extraction, and install atomically via temp directories.
- Local Remote Control Security & Error Honesty: Always authenticate remote HTTP requests via `secrets.compare_digest()` against a token of at least 16 chars, restrict POST `/api/cmd` strictly to the `COMMANDS` allowlist, keep `Cache-Control: no-store` and `X-Content-Type-Options: nosniff` headers, and never store or display port-bind error strings as if they were a clickable remote URL.
- Bilingual i18n Parity (`es` / `en`): Every key in `src/mirada/i18n.py:TEXTS` must provide non-empty `(es, en)` strings with identical `{placeholder}` field sets (enforced by `tests/test_config.py::test_language_option_and_translations`). Never overwrite a user-edited script when switching UI language.
- Packaging, Metadata & Release Parity: Keep `__version__` in `src/mirada/__init__.py` synchronized with the latest `<release>` entry in `data/io.github.jleiva831.mirada.metainfo.xml` and `CHANGELOG.md`. Preserve launcher isolation (`python3 -I -B`), bundled third-party license notices, and clean `desktop-file-validate`, `appstreamcli validate --no-net`, and `shellcheck` checks.
- Code Style & Inspection Discipline: Never guess a PySide6 method signature, config key, or i18n key — inspect `src/mirada/` and `tests/` first. Keep comments and code consistent with the language of the file being edited (`CONTRIBUTING.md`).

## Definition of done for a milestone

1. `ruff check .` passes with 0 errors.
2. `QT_QPA_PLATFORM=offscreen pytest -v` passes with 0 failures, including all existing suites (90 baseline across 8 suites; `61 passed, 2 skipped` in pure-Python `PYTHONPATH="src" pytest -v`) and new unit/smoke tests for this milestone.
3. `desktop-file-validate data/mirada.desktop` and `appstreamcli validate --no-net data/io.github.jleiva831.mirada.metainfo.xml` pass with 0 errors (plus `shellcheck packaging/*.sh packaging/test/*.sh` whenever packaging scripts are touched).
4. Deliverables specified in [SPEC.md](SPEC.md) for the active milestone are verified in runtime/terminal.
5. [SPEC.md](SPEC.md) and [PROGRESS.md](PROGRESS.md) updated with deliverable summary, test counts, and completed checklists.
6. Committed on branch `feat/<ID>-<name>`, `fix/<ID>-<name>`, or `chore/<ID>-<name>` with a descriptive conventional commit message.

## Do not

- Refactor or alter code outside this milestone's designated scope.
- "Improve" or silently modify existing voice calibration formulas, geometry clamping math, config defaults/keys, or packaging license/isolation scripts without explicit instruction or active [SPEC.md](SPEC.md) milestone scope.
- Import `PySide6` inside Qt-free modules (`config.py`, `audio.py`, `geometry.py`, `i18n.py`, `aligner.py`, `speech_models.py`, `speech.py`).
- Mark work complete that you have not executed and verified in the terminal.
