# Mirada — Architecture, Hardening & Feature Progress

Tracking Round 1 bilingual UI finalization, reliability, security, and polish milestones from [SPEC.md](SPEC.md) under [AGENTS.md](AGENTS.md) rules.

---

## Baseline Verification
- **Test Regression Baseline:** 58/58 tests passing across 5 test suites (`tests/test_audio.py`, `tests/test_config.py`, `tests/test_geometry.py`, `tests/test_gui_smoke.py`, `tests/test_remote.py`) via `PYTHONPATH="src:$HOME/.local/share/mirada/venv/lib/python3.14/site-packages" QT_QPA_PLATFORM=offscreen pytest -v` (and `37 passed, 2 skipped` without PySide6).
- **Lint Status:** `ruff check .` passing with 0 errors.
- **Desktop & AppStream Metadata:** `desktop-file-validate data/mirada.desktop` and `appstreamcli validate --no-net data/io.github.jleiva831.mirada.metainfo.xml` passing (`v0.5.0` release parity verified; `uv build` produces clean sdist + wheel).
- **Prior Releases:** `v0.1.0`–`v0.4.1` (`main` at `de102aa`, including `.deb`, self-updating `AppImage` + `.zsync`, and AppStream metadata; `v0.5.0` prepared on `chore/HARDEN-04-render-polish-release`).
- **Active Roadmap (Round 1 — Bilingual UI Finalization, Reliability & Hardening):** **5/5 COMPLETED** (`I18N-01` `COMPLETED` on `feat/I18N-01-bilingual-es-en-polish`; `HARDEN-01` `COMPLETED` on `fix/HARDEN-01-lifecycle-colors-audio-race`; `HARDEN-02` `COMPLETED` on `fix/HARDEN-02-atomic-io-voice-idle`; `HARDEN-03` `COMPLETED` on `fix/HARDEN-03-remote-ux-and-security`; `HARDEN-04` `COMPLETED` on `chore/HARDEN-04-render-polish-release`).

---

## Work Package Roadmap (from SPEC.md)

| Priority | ID | Work Package | Findings | Status | Target Deliverables | Verification Target |
| :---: | :---: | :--- | :---: | :---: | :--- | :--- |
| **1** | **I18N-01** | **Bilingual UI (`es`/`en`) Finalization, Lint Fix & Docs Sync (Effort: S)** | #1, #6 | `COMPLETED` | `src/mirada/i18n.py`<br>`src/mirada/config.py`<br>`src/mirada/app.py`<br>`src/mirada/prompter.py`<br>`src/mirada/settings.py`<br>`src/mirada/remote.py`<br>`tests/test_config.py`<br>`tests/test_gui_smoke.py`<br>`tests/test_remote.py`<br>`README.md`<br>`README.en.md`<br>`CONTRIBUTING.md`<br>`CHANGELOG.md` | Clean `ruff check .` (0 errors) + `43/43` pytest tests across 5 suites + clean `desktop-file-validate` & `appstreamcli validate --no-net`; branch `feat/I18N-01-bilingual-es-en-polish` |
| **2** | **HARDEN-01** | **Prompter Lifecycle, Color Sanitization & Audio Thread Safety (Effort: M)** | #2, #3, #4, #11 | `COMPLETED` | `src/mirada/prompter.py`<br>`src/mirada/audio.py`<br>`src/mirada/config.py`<br>`src/mirada/settings.py`<br>`tests/test_audio.py`<br>`tests/test_config.py`<br>`tests/test_gui_smoke.py` | Clean `Prompter` screen-signal disconnect on close, `None` screen guard, `notch_height` max `1200`, lock-free `VoiceMeter.feed()` snapshot, `#RRGGBB` validation & HTML escaping; `ruff check .` + `48/48` pytest tests; branch `fix/HARDEN-01-lifecycle-colors-audio-race` |
| **3** | **HARDEN-02** | **Atomic Script I/O, Error Dialogs, Live Voice Settings & Idle Efficiency (Effort: M)** | #5, #8, #9, #12 | `COMPLETED` | `src/mirada/app.py`<br>`src/mirada/prompter.py`<br>`src/mirada/i18n.py`<br>`tests/test_gui_smoke.py` | Atomic dirty-checked `guion.md` autosave, `OSError`-safe open/save dialogs, live `VoiceMeter` reconfigure in Settings, `max_offset()` scroll clamp, remote-gated `state_timer`; `ruff check .` + `53/53` pytest tests; branch `fix/HARDEN-02-atomic-io-voice-idle` |
| **4** | **HARDEN-03** | **Remote Control Error Honesty, Token Permissions & Disconnect UX (Effort: S)** | #7, #10, #14 | `COMPLETED` | `src/mirada/remote.py`<br>`src/mirada/app.py`<br>`src/mirada/config.py`<br>`src/mirada/i18n.py`<br>`tests/test_remote.py`<br>`tests/test_config.py`<br>`tests/test_gui_smoke.py` | Distinct `RemoteBridge.error` vs URL, `0o600` `config.json` permissions (`0o700` dir), remote web UI disconnect notice, `pytest.importorskip` in `test_remote.py`; `ruff check .` + `57/57` pytest tests (`37 passed, 2 skipped` without PySide6); branch `fix/HARDEN-03-remote-ux-and-security` |
| **5** | **HARDEN-04** | **Prompter Rendering Polish & Release Readiness (`v0.5.0`) (Effort: S)** | #13, release | `COMPLETED` | `src/mirada/prompter.py`<br>`src/mirada/app.py`<br>`src/mirada/config.py`<br>`src/mirada/remote.py`<br>`src/mirada/settings.py`<br>`src/mirada/__init__.py`<br>`CHANGELOG.md`<br>`data/io.github.jleiva831.mirada.metainfo.xml`<br>`tests/test_gui_smoke.py` | Clipped `QLinearGradient` fade in `paintEvent`, unused legacy aliases removed, `v0.5.0` version/AppStream/CHANGELOG parity, clean `ruff check .`, `58/58` pytest tests (`37 passed, 2 skipped` without PySide6), `uv build`, `desktop-file-validate`, `appstreamcli validate --no-net`; branch `chore/HARDEN-04-render-polish-release` |

---

## Detailed Work Package Checklists

### Work Package 1: I18N-01 — Bilingual UI (`es`/`en`) Finalization, Lint Fix & Docs Sync
- **Status:** [x] **COMPLETED** (Priority 1 • Effort: S • Branch: `feat/I18N-01-bilingual-es-en-polish`)
- **Verification:** `ruff check .` (0 errors), `QT_QPA_PLATFORM=offscreen pytest -v` (`43/43` passed across 5 suites), `desktop-file-validate data/mirada.desktop` (ok), `appstreamcli validate --no-net data/io.github.jleiva831.mirada.metainfo.xml` (ok), Qt-free import check on `config.py`, `audio.py`, `geometry.py`, `i18n.py` (ok).
- **Tasks**:
  - [x] Create Qt-free `src/mirada/i18n.py` (`LANGUAGES`, `LANG_CODES`, `TEXTS`, `tr()`) with full Spanish (`es`) and English (`en`) UI, help, sample script, and remote strings.
  - [x] Persist and sanitize `"language"` in `src/mirada/config.py` and wire dynamic UI/remote translation across `app.py`, `settings.py`, `prompter.py`, and `remote.py`.
  - [x] Add i18n placeholder-parity, GUI language-switching, and English remote tests in `tests/test_config.py`, `tests/test_gui_smoke.py`, and `tests/test_remote.py` (`43/43` passing across 5 suites).
  - [x] Fix `UP038` lint errors in `src/mirada/config.py:L90,L98` (`isinstance(..., int | float)`) so `ruff check .` passes cleanly.
  - [x] Update `README.en.md`, `README.md`, `CONTRIBUTING.md`, and `CHANGELOG.md` to reflect bilingual UI support and current module layout (`geometry.py`, `i18n.py`).
  - [x] Verify `ruff check .`, `QT_QPA_PLATFORM=offscreen pytest -v`, `desktop-file-validate`, and `appstreamcli validate --no-net`, then commit on branch.

### Work Package 2: HARDEN-01 — Prompter Lifecycle, Color Sanitization & Audio Thread Safety
- **Status:** [x] **COMPLETED** (Priority 2 • Effort: M • Branch: `fix/HARDEN-01-lifecycle-colors-audio-race`)
- **Verification:** `ruff check .` (0 errors), `QT_QPA_PLATFORM=offscreen pytest -v` (`48/48` passed across 5 suites), `desktop-file-validate data/mirada.desktop` (ok), `appstreamcli validate --no-net data/io.github.jleiva831.mirada.metainfo.xml` (ok), Qt-free import check on `config.py`, `audio.py`, `geometry.py`, `i18n.py` (ok).
- **Tasks**:
  - [x] Replace undisconnected screen-signal lambdas in `src/mirada/prompter.py` with bound slots and disconnect all `QGuiApplication`/`QScreen` signals in `closeEvent()`.
  - [x] Guard `target_screen()` callers in `prompter.py` and `settings.py` against `None`, and align `SettingsDialog.nh` max with `RANGES["notch_height"]` (`1200`).
  - [x] Snapshot `samples = self._samples` in `VoiceMeter.feed()` (`src/mirada/audio.py`) to eliminate the callback/UI race with `end_capture()`.
  - [x] Validate `text_color` / `accent_color` as `#RRGGBB` in `config.sanitize()` and HTML-escape color values in `Prompter.build_doc()`.
  - [x] Add unit & GUI smoke regression tests and verify `ruff check .` + `QT_QPA_PLATFORM=offscreen pytest -v`.

### Work Package 3: HARDEN-02 — Atomic Script I/O, Error Dialogs, Live Voice Settings & Idle Efficiency
- **Status:** [x] **COMPLETED** (Priority 3 • Effort: M • Branch: `fix/HARDEN-02-atomic-io-voice-idle`)
- **Verification:** `ruff check .` (0 errors), `QT_QPA_PLATFORM=offscreen pytest -v` (`53/53` passed across 5 suites), `desktop-file-validate data/mirada.desktop` (ok), `appstreamcli validate --no-net data/io.github.jleiva831.mirada.metainfo.xml` (ok), Qt-free import check on `config.py`, `audio.py`, `geometry.py`, `i18n.py` (ok).
- **Tasks**:
  - [x] Make `MainWindow.save_internal()` write `guion.md` atomically via `.md.tmp` + `replace()` and skip unchanged disk writes with a `_dirty` flag.
  - [x] Catch `OSError` in `MainWindow.open_file()` / `save_file()` and display localized error dialogs/status feedback.
  - [x] Reconfigure `self.voice` (start/stop/restart device) inside `MainWindow.open_settings()` when the prompter is open.
  - [x] Extract `Prompter.max_offset()` and clamp `handle_remote("fwd")` and `wheelEvent()` scrolling to `[0.0, max_offset()]`.
  - [x] Run `MainWindow.state_timer` only when remote control is enabled.
  - [x] Add regression tests and verify `ruff check .` + `QT_QPA_PLATFORM=offscreen pytest -v`.

### Work Package 4: HARDEN-03 — Remote Control Error Honesty, Token Permissions & Disconnect UX
- **Status:** [x] **COMPLETED** (Priority 4 • Effort: S • Branch: `fix/HARDEN-03-remote-ux-and-security`)
- **Verification:** `ruff check .` (0 errors), `QT_QPA_PLATFORM=offscreen pytest -v` (`57/57` passed across 5 suites; `37 passed, 2 skipped` without PySide6), `desktop-file-validate data/mirada.desktop` (ok), `appstreamcli validate --no-net data/io.github.jleiva831.mirada.metainfo.xml` (ok), Qt-free import check on `config.py`, `audio.py`, `geometry.py`, `i18n.py` (ok), `node --check` on generated ES/EN remote `<script>` (ok).
- **Tasks**:
  - [x] Track `RemoteBridge.error` separately from the returned URL and render port-bind failures honestly in `MainWindow.show_help()` and `update_status()`.
  - [x] Enforce `0o600` file permissions on `config.json` in `config.save_conf()` so `remote_token` is protected on multi-user Linux systems.
  - [x] Display a localized disconnected notice in the embedded remote HTML page when `/api/state` polling fails.
  - [x] Use `pytest.importorskip("PySide6.QtCore")` in `tests/test_remote.py`, add regression tests, and verify `ruff check .` + `QT_QPA_PLATFORM=offscreen pytest -v`.

### Work Package 5: HARDEN-04 — Prompter Rendering Polish & Release Readiness (`v0.5.0`)
- **Status:** [x] **COMPLETED** (Priority 5 • Effort: S • Branch: `chore/HARDEN-04-render-polish-release`)
- **Verification:** `ruff check .` (0 errors), `QT_QPA_PLATFORM=offscreen pytest -v` (`58/58` passed across 5 suites; `37 passed, 2 skipped` without PySide6), `uv build` (`mirada-0.5.0.tar.gz` + `mirada-0.5.0-py3-none-any.whl` ok), `desktop-file-validate data/mirada.desktop` (ok), `appstreamcli validate --no-net data/io.github.jleiva831.mirada.metainfo.xml` (ok), version parity check (`0.5.0` across `__init__.py`, `CHANGELOG.md`, and AppStream XML ok), Qt-free import check on `config.py`, `audio.py`, `geometry.py`, `i18n.py` (ok). Not checked: `shellcheck` (not installed locally; no packaging scripts changed).
- **Tasks**:
  - [x] Replace the 30-strip bottom fade loop in `Prompter.paintEvent()` with a single `QLinearGradient` clipped to the rounded background `QPainterPath` and add corner-clipping smoke test.
  - [x] Audit legacy constants (`HELP`, `SAMPLE`, `REMOTE_PAGE`) and `SettingsDialog` live calibration language behavior: removed unused aliases and documented fixed-until-accepted dialog language in `SettingsDialog`.
  - [x] Synchronize `src/mirada/__init__.py:__version__`, `CHANGELOG.md`, and `data/io.github.jleiva831.mirada.metainfo.xml` for `v0.5.0`, and verify `ruff check .`, `QT_QPA_PLATFORM=offscreen pytest -v`, `uv build`, `desktop-file-validate`, and `appstreamcli validate --no-net`.
