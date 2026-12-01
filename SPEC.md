# Mirada — Architecture, Audit & Hardening Specification
**Updated:** 2026-12-01 (`I18N-01`, `HARDEN-01` through `HARDEN-04` Completed)  
**Baseline Verified:** 58/58 tests passing across 5 suites (`QT_QPA_PLATFORM=offscreen pytest -v` via `PYTHONPATH="src:$HOME/.local/share/mirada/venv/lib/python3.14/site-packages"`; `37 passed, 2 skipped` without PySide6), `ruff check .` passing with 0 errors, `uv build` (`mirada-0.5.0` sdist + wheel) passing, `desktop-file-validate data/mirada.desktop` passing, `appstreamcli validate --no-net data/io.github.jleiva831.mirada.metainfo.xml` passing  
**Prior Releases:** `v0.1.0` through `v0.4.1` (`de102aa` on `main`, plus AppImage `.zsync` update info and AppStream metadata; `v0.5.0` release metadata prepared on `chore/HARDEN-04-render-polish-release`)  
**Active Roadmap:** Round 1 — Bilingual UI Finalization, Reliability & Hardening (`I18N-01`, `HARDEN-01` through `HARDEN-04`, `5/5 COMPLETED`)

---

## Executive Summary

**What this repo does:** Mirada is a Linux desktop teleprompter (Python 3.10+ / PySide6 / NumPy / sounddevice) that displays a script in an always-on-top notch strip directly under the webcam or in a resizable floating window, advances text automatically while the user speaks using local volume tracking with 3-second noise calibration, jumps between `#` sections, and offers an optional local-Wi-Fi HTTP remote control. It ships via `install.sh` (`~/.local`), `.deb`, and self-updating `AppImage` packages.  
**Assumed runtime:** Single-user Linux desktop (X11 or Wayland via XWayland, single or multi-monitor layouts with top/bottom panels, optional PortAudio/ALSA/PipeWire microphone, optional trusted LAN Wi-Fi for phone control) targeting Debian 12/13, Ubuntu 22.04/24.04, Fedora, Arch, and generic x86_64 AppImage hosts.

**Verdict:** All Round 1 work packages (`I18N-01`, `HARDEN-01` through `HARDEN-04`) and all 14 audit findings (#1–#14) are complete and verified (`58/58` green, `ruff check .` 0 errors, `uv build` clean, AppStream/desktop/changelog synced to `v0.5.0`). Ready to merge and tag `v0.5.0`.  
**Lean Opportunity:** Completed in `HARDEN-04` — replaced the 30-strip per-frame fade loop in `Prompter.paintEvent()` with a single clipped `QLinearGradient` and removed unused module-level legacy aliases (`HELP`, `SAMPLE`, `REMOTE_PAGE`).

---

## Architecture & Module Map

| Module / Path | Qt-Free | Responsibility & Key Contracts |
| :--- | :---: | :--- |
| `src/mirada/config.py` | Yes | XDG paths (`~/.config/mirada/{config.json,guion.md}`), `DEFAULTS`, `RANGES`, `sanitize()`, atomic `save_conf()`, `load_conf()`, `parse_sections()`, `reading_minutes()`. |
| `src/mirada/i18n.py` | Yes | Bilingual Spanish/English catalog (`LANGUAGES`, `LANG_CODES`, `TEXTS`, `tr()`). |
| `src/mirada/geometry.py` | Yes | Pure screen math (`top_panel_height()`, `notch_rect()`, `intersection_area()`, `fit_floating()`, `CAMERA_PRESETS`) on `(x, y, w, h)` tuples. |
| `src/mirada/audio.py` | Yes | Optional `numpy` + `sounddevice` import (`AUDIO_OK` fallback), `threshold_for()`, `sensitivity_for_threshold()`, P90 `calibrate()`, `rms_to_level()`, and `VoiceMeter` (PortAudio callback thread). |
| `src/mirada/prompter.py` | No | Frameless always-on-top `Prompter(QWidget)` (`notch` / `floating`), adaptive battery timer (`FPS_MOVING=16`, `FPS_VOICE=50`, `FPS_IDLE=250`), HTML `QTextDocument`, mirror paint, keyboard/mouse/remote controls, display-change listeners. |
| `src/mirada/settings.py` | No | `SettingsDialog(QDialog)` covering language, mode, screen picker, camera presets, panel mode, notch dimensions, typography/color/opacity, speed, voice sensitivity + 3 s live noise calibration, mic selector, countdown, hover pause, mirror, and remote port. |
| `src/mirada/remote.py` | No | `RemoteBridge(QObject)` running stdlib `ThreadingHTTPServer` on a daemon thread, constant-time token auth (`secrets.compare_digest`), `COMMANDS` allowlist, localized mobile HTML UI (`remote_page()`). |
| `src/mirada/app.py` | No | `MainWindow(QMainWindow)` script editor, toolbar/shortcuts, autosave & remote state timers, `setup_platform()` XWayland fallback, CLI entrypoint (`--start`, `--version`, `--help`). |
| `data/` & `packaging/` | N/A | Desktop entry (`data/mirada.desktop`), AppStream metadata (`data/io.github.jleiva831.mirada.metainfo.xml`), `.deb` and AppImage build/test scripts (`packaging/`), and GitHub Actions (`ci.yml`, `release.yml`). |

---

## Audit Findings

### Must Fix

1. **[Resolved in `I18N-01`] CI lint fails (`UP038`) on tuple `isinstance` calls in `config.py`** (`src/mirada/config.py:L90`, `L98`)
   - **What this is:** Config type validation inside `sanitize()` checked on every push/PR by `.github/workflows/ci.yml` (`ruff check .`).
   - **Problem:** `pyproject.toml` enables `UP` rules with `target-version = "py310"`; under `ruff 0.11.11`, `isinstance(val, (int, float))` at `L90` and `isinstance(x, (int, float))` at `L98` fail lint with exit code 1 (`UP038`).
   - **Fix:** Replace `(int, float)` with `int | float` (supported natively on Python 3.10+ and clean across ruff 0.6–0.12+).
   - **If we skip it:** Local lint and CI jobs using ruff 0.11.x fail immediately before tests even run.

2. **[Resolved in `HARDEN-01`] Dangling screen-signal lambdas in `Prompter` leak widgets and crash on display changes** (`src/mirada/prompter.py:L59`, `L78-L88`, `L378-L382`)
   - **What this is:** Multi-monitor / panel hotplug listeners wired inside `Prompter.__init__` on `QGuiApplication` and every `QScreen`.
   - **Problem:** `Prompter` sets `WA_DeleteOnClose` (`L59`), so C++ deletes the widget when closed, yet `screenRemoved`, `primaryScreenChanged`, `geometryChanged`, and `availableGeometryChanged` are bound to anonymous Python lambdas (`lambda _s: self._schedule_apply()`) and are never disconnected in `closeEvent`. Every start/stop cycle retains a zombie closure reference to `self`, and any subsequent resolution, panel, or monitor change invokes `self._schedule_apply()` -> `self.isVisible()` on a destroyed C++ QWidget (`RuntimeError: Internal C++ object (Prompter) already deleted`).
   - **Fix:** Replace the lambdas with a bound slot method (`_on_screen_changed`), track watched screens, and disconnect all `QGuiApplication` and `QScreen` signals cleanly in `closeEvent()`.
   - **If we skip it:** Repeatedly opening/closing the prompter leaks memory and crashes Mirada the next time a laptop docks/undocks or a panel changes size.

3. **[Resolved in `HARDEN-01`] PortAudio callback thread races with `VoiceMeter.end_capture()`** (`src/mirada/audio.py:L80-L86`, `L125-L126`, `L133-L135`)
   - **What this is:** Live background-noise capture used during the 3-second calibration flow in `SettingsDialog`.
   - **Problem:** `VoiceMeter._cb()` calls `self.feed()` from the PortAudio audio thread, where `if self._samples is not None: self._samples.append(lvl)` performs a non-atomic check-then-use while the Qt main thread runs `end_capture()` (`out, self._samples = self._samples or [], None`). If `end_capture()` sets `self._samples = None` between `L125` and `L126`, the callback raises `AttributeError: 'NoneType' object has no attribute 'append'` on the audio thread.
   - **Fix:** Snapshot the reference locally (`samples = self._samples`) before checking `if samples is not None: samples.append(lvl)` so capture stop is lock-free and race-free without blocking the audio callback.
   - **If we skip it:** Finishing or canceling noise calibration intermittently throws uncaught exceptions inside the PortAudio stream callback.

4. **[Resolved in `HARDEN-01`] Unvalidated config colors are interpolated raw into Qt Rich Text HTML** (`src/mirada/config.py:L37-L38`, `L93-L95`, `src/mirada/prompter.py:L119-L123`)
   - **What this is:** `text_color` and `accent_color` settings loaded from `config.json` and rendered into `QTextDocument.setHtml()`.
   - **Problem:** `sanitize()` accepts any arbitrary `str` for `text_color` and `accent_color`, and `Prompter.build_doc()` formats them directly into `<p style="color:{c['accent_color']};...">` without `#RRGGBB` validation or `html.escape()`. A corrupted or crafted `config.json` value breaks HTML styling, renders invisible text (`QColor` invalid), or injects arbitrary Qt rich-text markup.
   - **Fix:** Validate `text_color` and `accent_color` against `^#[0-9a-fA-F]{6}$` in `config.sanitize()` (falling back to `DEFAULTS`) and escape them in `build_doc()`.
   - **If we skip it:** Hand-edited or corrupted color values in `config.json` break prompter rendering or silently turn script text black.

5. **[Resolved in `HARDEN-02`] Non-atomic autosave and unguarded file open/save crash on I/O errors** (`src/mirada/app.py:L105-L135`)
   - **What this is:** Script persistence (`save_internal()`, `open_file()`, `save_file()`, `save_as()`).
   - **Problem:** Unlike `save_conf()` (which writes `.tmp` and calls `replace()`), `save_internal()` overwrites `~/.config/mirada/guion.md` directly every 5 seconds, risking a 0-byte truncated script on crash or full disk. Meanwhile `open_file()` (`L118`) and `save_file()` (`L124`) do not catch `OSError`, so selecting an unreadable file or read-only directory raises an unhandled exception from the Qt slot.
   - **Fix:** Write `guion.md` atomically via `.md.tmp` + `replace()` (only when dirty), and wrap `open_file()` / `save_file()` in `try ... except OSError` displaying localized `QMessageBox.warning` / status errors.
   - **If we skip it:** A crash during autosave can wipe the user's script, and permission/disk errors crash file dialogs without feedback.

6. **[Resolved in `I18N-01`] Uncommitted bilingual i18n (`es`/`en`) lacks docs sync and first-run locale defaults** (`src/mirada/i18n.py`, `src/mirada/config.py:L28`, `README.en.md:L73`, `README.md`, `CONTRIBUTING.md:L29-L38`, `CHANGELOG.md`)
   - **What this is:** In-progress bilingual Spanish/English UI (`src/mirada/i18n.py` + 8 modified files currently uncommitted in working tree).
   - **Problem:** Code and tests for `es`/`en` are implemented and passing, but `README.en.md:L73` still states `"The interface is currently in Spanish"`, `CONTRIBUTING.md` omits `geometry.py` and `i18n.py` from its module table, `CHANGELOG.md` does not record the feature under `## Sin publicar`, and `src/mirada/config.py:L90,L98` still fails `ruff check .` (Finding #1).
   - **Fix:** Complete `I18N-01` by fixing the `UP038` lint errors, updating `README.en.md`, `README.md`, `CONTRIBUTING.md`, and `CHANGELOG.md`, and (if desired) documenting or adding safe locale detection when no `config.json` exists before committing cleanly.
   - **If we skip it:** Documentation contradicts shipped behavior and the working tree remains dirty and failing `ruff check .`.

---

### Should Fix

7. **[Resolved in `HARDEN-03`] Remote port-bind errors are stored and rendered as a clickable `remote_url`** (`src/mirada/remote.py:L155-L163`, `src/mirada/app.py:L161-L169`, `L204-L206`, `L213-L214`)
   - **What this is:** Return value of `RemoteBridge.start()` used by `MainWindow.apply_remote()`, `show_help()`, and `update_status()`.
   - **Problem:** When binding `ThreadingHTTPServer` raises `OSError` (e.g., port 8765 already in use), `start()` returns the localized error text, which `app.py` stores in `self.remote_url`. `show_help()` then displays `"Remote control: open on your phone\nCould not open port 8765: ..."`.
   - **Fix:** Track `self.remote.error` separately (or return `""` on failure while setting `self.remote.error`), and display error text cleanly in status/help without pretending it is a URL.
   - **If we skip it:** Users with a port conflict get confusing help instructions telling them to open an error message on their phone.

8. **[Resolved in `HARDEN-02`] Toggling voice or changing microphone in Settings while prompter is open does not update `VoiceMeter`** (`src/mirada/app.py:L188-L201`)
   - **What this is:** Live settings application in `MainWindow.open_settings()` while `self.prompter is not None`.
   - **Problem:** `open_settings()` calls `self.voice.set_sensitivity(...)`, `build_doc()`, and `apply_mode()`, but never starts, stops, or restarts `self.voice` when `conf["voice"]` or `conf["input_device"]` changed.
   - **Fix:** When `self.prompter is not None`, stop `self.voice` if `voice` was turned off, or (re)start `self.voice` with `self.conf["input_device"]` if `voice` was enabled or the device changed (surfacing `status.no_mic` on error).
   - **If we skip it:** Switching microphones or enabling voice tracking in Settings silently does nothing until the user closes and relaunches the prompter.

9. **[Resolved in `HARDEN-02`] Remote Forward and mouse wheel down can scroll past the bottom of the script** (`src/mirada/prompter.py:L245-L246`, `L269-L270`, `L328-L330`)
   - **What this is:** Manual scroll offset updates in `Prompter.handle_remote("fwd")` and `Prompter.wheelEvent()`.
   - **Problem:** `tick()` clamps `self.offset` to `max_off = max(0.0, self.doc.size().height() - self.text_rect().height() * 0.3)` (`L269-L270`), but `handle_remote("fwd")` and `wheelEvent()` only clamp the lower bound (`>= 0.0`), allowing scrolling arbitrarily far into empty black space.
   - **Fix:** Extract a `max_offset()` helper and clamp `self.offset` to `[0.0, self.max_offset()]` across `tick()`, `handle_remote()`, and `wheelEvent()`.
   - **If we skip it:** Scrolling too far down with the mouse wheel or phone remote leaves a blank prompter until the user scrolls back up repeatedly.

10. **[Resolved in `HARDEN-03`] `config.json` writes `remote_token` with default umask instead of `0600`** (`src/mirada/config.py:L120-L125`)
    - **What this is:** Atomic config save writing `~/.config/mirada/config.json`, which persists the bearer `remote_token`.
    - **Problem:** `tmp.write_text(...)` creates the file with the process's default umask (typically `0644`), making `remote_token` readable by other local users on shared Linux machines.
    - **Fix:** Set `0o600` permissions on the temp file before `tmp.replace(path)` (and `0o700` on `config_dir()` if created).
    - **If we skip it:** Local accounts on a shared machine can read `remote_token` and control an active Mirada session.

11. **[Resolved in `HARDEN-01`] Missing `None` screen guard in `target_screen()` callers and `notch_height` range mismatch (`800` vs `1200`)** (`src/mirada/prompter.py:L28-L35`, `L163-L173`, `src/mirada/settings.py:L95`, `L181-L184`, `src/mirada/config.py:L56`)
    - **What this is:** Monitor lookup in `Prompter.apply_mode()` / `SettingsDialog.update_panel_hint()` and notch height spinbox bounds.
    - **Problem:** If `QGuiApplication.primaryScreen()` momentarily returns `None` during a monitor disconnect/headless switch, `s.geometry()` raises `AttributeError`. Separately, `config.py:L56` allows `notch_height` up to `1200`, while `settings.py:L95` caps the spinbox at `800`, silently shrinking higher configured values on Save.
    - **Fix:** Guard `if scr is None: return` in `apply_mode()` / `update_panel_hint()`, and align `SettingsDialog.nh` range with `RANGES["notch_height"]` (`(60, 1200)`).
    - **If we skip it:** Transient zero-screen states crash the UI, and high-DPI users lose configured `notch_height > 800` when saving unrelated settings.

12. **[Resolved in `HARDEN-02`] Idle background disk and CPU churn from unconditional timers** (`src/mirada/app.py:L78-L84`, `L105-L111`, `L178-L185`)
    - **What this is:** `MainWindow.autosave` (5 s) and `MainWindow.state_timer` (500 ms).
    - **Problem:** `autosave` rewrites `guion.md` to SSD every 5 seconds indefinitely even when the document has not changed, and `state_timer` calls `parse_sections(self.editor.toPlainText(), ...)` twice per second even when `conf["remote"]` is `False`.
    - **Fix:** Track a `_dirty` flag toggled by `editor.textChanged` so `save_internal()` skips unchanged writes, and start/stop `state_timer` inside `apply_remote()` only when the remote server is active.
    - **If we skip it:** Leaving Mirada open wastes laptop battery and performs ~720 unnecessary SSD writes per hour.

---

### Nice to Have

13. **[Resolved in `HARDEN-04`] Bottom fade gradient paints 30 unclipped 1 px strips per frame outside rounded notch corners** (`src/mirada/prompter.py:L395-L408`, `L432-L437`)
    - **What this is:** Soft bottom fade drawn over scrolled text inside `Prompter.paintEvent()`.
    - **Problem:** `for i in range(int(grad_h)): p.fillRect(...)` issues up to 30 separate rectangle draw calls per frame at 60 FPS and paints full width (`0..w`) without clipping to the rounded notch/floating `QPainterPath`, slightly darkening the transparent corner pixels.
    - **Fix:** Clip to `path` and draw a single `QLinearGradient` rectangle.
    - **If we skip it:** Minor visual bleed on rounded corners and avoidable per-frame paint overhead.

14. **[Resolved in `HARDEN-03`] Remote web UI silently hides disconnects, and `test_remote.py` hard-imports `PySide6`** (`src/mirada/remote.py:L38-L42`, `tests/test_remote.py:L6`)
    - **What this is:** Embedded phone remote polling loop (`load()`) and remote unit test collection.
    - **Problem:** `load()` uses `catch(e){}` so when Mirada closes or Wi-Fi drops, the phone UI shows stale `"Running"` state indefinitely. In tests, `tests/test_remote.py:L6` directly imports `PySide6.QtCore` instead of `pytest.importorskip("PySide6.QtCore")` like `test_gui_smoke.py:L8`.
    - **Fix:** Display a localized disconnected status message in `catch(e)` on the remote page, and use `pytest.importorskip("PySide6.QtCore")` in `tests/test_remote.py`.
    - **If we skip it:** Phone users cannot tell whether the remote lost connection, and headless pure-Python test runs fail collection instead of skipping Qt tests cleanly.

*(2 smaller notes — resolved in `HARDEN-04`: unused legacy constants `HELP`, `SAMPLE`, and `REMOTE_PAGE` had zero internal or packaging callers and were removed; `SettingsDialog` intentionally keeps `self._lang` fixed for the dialog lifetime so all labels, panel hints, and calibration messages stay in one consistent language until OK applies the new language.)*

---

### Not Checked

- Live microphone capture and 3-second noise calibration with physical ALSA/PipeWire/JACK audio hardware.
- Interactive compositor behavior (`WindowStaysOnTopHint`, panel geometry changes, physical multi-monitor hotplug) on real GNOME/KDE/XFCE X11 and Wayland sessions.
- End-to-end Docker builds and container tests for `.deb` and `AppImage` (`packaging/build-deb.sh`, `packaging/build-appimage.sh`, `packaging/test/test-deb.sh`, `packaging/test/test-appimage.sh`) and `shellcheck` (not installed locally in this environment).

---

## Design Constraints (Zero New Dependencies)

- Use Python 3.10+ stdlib and existing dependencies (`PySide6-Essentials`, `numpy`, `sounddevice`) only — zero new runtime or dev packages.
- Preserve Qt-free purity of `config.py`, `audio.py`, `geometry.py`, and `i18n.py`.
- Keep existing `~/.config/mirada/config.json` and `~/.config/mirada/guion.md` files fully backward-compatible on upgrade.
- Implement **one milestone per session** (`I18N-01`, then `HARDEN-01` through `HARDEN-04`), stopping at each milestone boundary after full verification.

---

## Round 1 — Bilingual UI Finalization, Reliability & Hardening Work Packages

| Priority | ID | Work Package | Findings Covered | Effort | Status | Branch |
| :---: | :---: | :--- | :---: | :---: | :---: | :--- |
| **1** | **I18N-01** | **Bilingual UI (`es`/`en`) Finalization, Lint Fix & Docs Sync** | #1, #6 | S | `COMPLETED` | `feat/I18N-01-bilingual-es-en-polish` |
| **2** | **HARDEN-01** | **Prompter Lifecycle, Color Sanitization & Audio Thread Safety** | #2, #3, #4, #11 | M | `COMPLETED` | `fix/HARDEN-01-lifecycle-colors-audio-race` |
| **3** | **HARDEN-02** | **Atomic Script I/O, Error Dialogs, Live Voice Settings & Idle Efficiency** | #5, #8, #9, #12 | M | `COMPLETED` | `fix/HARDEN-02-atomic-io-voice-idle` |
| **4** | **HARDEN-03** | **Remote Control Error Honesty, Token Permissions & Disconnect UX** | #7, #10, #14 | S | `COMPLETED` | `fix/HARDEN-03-remote-ux-and-security` |
| **5** | **HARDEN-04** | **Prompter Rendering Polish & Release Readiness (`v0.5.0`)** | #13, release parity | S | `COMPLETED` | `chore/HARDEN-04-render-polish-release` |

### I18N-01: Bilingual UI (`es`/`en`) Finalization, Lint Fix & Docs Sync
- [x] Add Qt-free translation catalog `src/mirada/i18n.py` (`LANGUAGES`, `LANG_CODES`, `TEXTS`, `tr()`) covering all Spanish (`es`) and English (`en`) UI, help, sample script, and remote strings.
- [x] Add `"language"` to `src/mirada/config.py` (`DEFAULTS`, `LANGUAGES`, `sanitize()`, `parse_sections()`) and wire live language switching across `app.py`, `settings.py`, `prompter.py`, and `remote.py` without overwriting edited user scripts.
- [x] Add translation placeholder-parity, GUI language-switch, and English remote tests in `tests/test_config.py`, `tests/test_gui_smoke.py`, and `tests/test_remote.py` (`43/43` tests passing across 5 suites).
- [x] Fix `UP038` lint violations in `src/mirada/config.py:L90,L98` (`int | float`) so `ruff check .` passes with 0 errors.
- [x] Update `README.en.md` (remove outdated "interface is currently in Spanish" note), `README.md`, `CONTRIBUTING.md` (document `geometry.py` and `i18n.py`), and `CHANGELOG.md` (`## Sin publicar`) for bilingual ES/EN support.
- [x] Verify `ruff check .`, `QT_QPA_PLATFORM=offscreen pytest -v`, `desktop-file-validate data/mirada.desktop`, and `appstreamcli validate --no-net data/io.github.jleiva831.mirada.metainfo.xml`, then commit cleanly.

### HARDEN-01: Prompter Lifecycle, Color Sanitization & Audio Thread Safety
- [x] Replace anonymous screen-signal lambdas in `src/mirada/prompter.py` with bound slots, track watched `QScreen` instances, and disconnect all `QGuiApplication`/`QScreen` connections in `closeEvent()`.
- [x] Guard `target_screen()` callers in `src/mirada/prompter.py:apply_mode()` and `src/mirada/settings.py:update_panel_hint()` when no screen is available (`None`), and align `SettingsDialog.nh` max with `RANGES["notch_height"]` (`1200`).
- [x] Snapshot `samples = self._samples` inside `VoiceMeter.feed()` (`src/mirada/audio.py`) to eliminate the check-then-append race with `end_capture()`.
- [x] Validate `text_color` and `accent_color` as `#RRGGBB` hex in `config.sanitize()` (`src/mirada/config.py`) and HTML-escape style values in `Prompter.build_doc()` (`src/mirada/prompter.py`).
- [x] Add regression tests covering prompter open/close screen-signal cleanup, invalid color rejection/escaping, `notch_height` upper bound, and concurrent `feed()`/`end_capture()` safety.

### HARDEN-02: Atomic Script I/O, Error Dialogs, Live Voice Settings & Idle Efficiency
- [x] Make `MainWindow.save_internal()` (`src/mirada/app.py`) write `~/.config/mirada/guion.md` atomically via `.md.tmp` + `replace()` and skip writes when editor content is unchanged (`_dirty` flag).
- [x] Catch `OSError` in `MainWindow.open_file()` and `save_file()`, surfacing localized error feedback (`src/mirada/i18n.py`) instead of unhandled tracebacks.
- [x] Update `MainWindow.open_settings()` to start, stop, or restart `self.voice` when `voice` or `input_device` changes while `self.prompter` is open.
- [x] Extract `Prompter.max_offset()` and clamp `self.offset` in `handle_remote("fwd")` and `wheelEvent()` as well as `tick()`.
- [x] Start `MainWindow.state_timer` only when `conf["remote"]` is active (stop it when disabled) to eliminate idle 500 ms `parse_sections()` polling.
- [x] Add regression tests covering atomic/dirty autosave, file I/O error handling, live voice setting changes, scroll upper-bound clamping, and idle timer gating.

### HARDEN-03: Remote Control Error Honesty, Token Permissions & Disconnect UX
- [x] Separate `RemoteBridge.error` from the returned URL in `src/mirada/remote.py:start()` and update `MainWindow.apply_remote()`, `show_help()`, and `update_status()` (`src/mirada/app.py`) so port-bind errors are displayed honestly as errors rather than as phone URLs.
- [x] Restrict `config.json` file permissions to `0o600` during atomic `save_conf()` (`src/mirada/config.py`) so `remote_token` is not world-readable.
- [x] Show a localized disconnected indicator in the remote control web UI (`src/mirada/remote.py`, `src/mirada/i18n.py`) when `/api/state` polling fails.
- [x] Switch `tests/test_remote.py` to `pytest.importorskip("PySide6.QtCore")` and add regression tests for port-conflict error separation, `0600` config permissions, and localized disconnect text.

### HARDEN-04: Prompter Rendering Polish & Release Readiness (`v0.5.0`)
- [x] Replace the per-pixel bottom fade loop in `Prompter.paintEvent()` (`src/mirada/prompter.py`) with a single `QLinearGradient` clipped to the rounded background `QPainterPath`, verified by corner-alpha smoke test (`tests/test_gui_smoke.py::test_prompter_fade_clipped_to_rounded_corners`).
- [x] Review module-level legacy constants (`HELP`, `SAMPLE`, `REMOTE_PAGE`) and `SettingsDialog` live calibration language consistency: removed the 3 unused aliases (`app.py`, `config.py`, `remote.py`) and documented `SettingsDialog._lang` as intentionally fixed until accepted (`settings.py`).
- [x] Prepare release parity for `v0.5.0`: synchronized `src/mirada/__init__.py:__version__`, `CHANGELOG.md`, and `data/io.github.jleiva831.mirada.metainfo.xml` `<release>` entry, and verified `ruff check .`, `QT_QPA_PLATFORM=offscreen pytest -v` (`58/58`), `uv build` (`mirada-0.5.0` sdist + wheel), `desktop-file-validate`, and `appstreamcli validate --no-net` (`shellcheck` not installed locally; packaging scripts untouched).
