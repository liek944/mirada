# Mirada — Architecture, Audit & Hardening Specification
**Updated:** 2026-12-01 (Round 1 Completed; Round 2 `SPEECH-01` & `SPEECH-02` Completed)  
**Baseline Verified:** 90/90 tests passing across 8 suites (`QT_QPA_PLATFORM=offscreen pytest -v` via `PYTHONPATH="src:$HOME/.local/share/mirada/venv/lib/python3.14/site-packages"`; `61 passed, 2 skipped` in pure-Python `PYTHONPATH="src" pytest -v` without PySide6/sounddevice), `ruff check .` passing with 0 errors, `desktop-file-validate data/mirada.desktop` passing, `appstreamcli validate --no-net data/io.github.jleiva831.mirada.metainfo.xml` passing, `bash -n install.sh` passing, Qt-free import check passing  
**Prior Releases:** `v0.1.0` through `v0.4.1`, plus `v0.5.0` landed on `main` (`69364c2`); `SPEECH-01` landed on `feat/SPEECH-01-word-tracking` (`4c7e584`); `SPEECH-02` landed on `fix/SPEECH-02-word-tracking-hardening`  
**Active Roadmap:** Round 2 — Offline Word-Tracking Teleprompter (`SPEECH-01` through `SPEECH-02`, `2/2 COMPLETED`; Round 1 `I18N-01`, `HARDEN-01`–`HARDEN-04` `5/5 COMPLETED`)

---

## Executive Summary

**What this repo does:** Mirada is a Linux desktop teleprompter (Python 3.10+ / PySide6 / NumPy / sounddevice, with optional `sherpa-onnx` offline speech recognition) that displays a script in an always-on-top notch strip directly under the webcam or in a resizable floating window, advances text automatically while the user speaks using local volume tracking with 3-second noise calibration or offline EN/ES word tracking, jumps between `#` sections, and offers an optional local-Wi-Fi HTTP remote control. It ships via `install.sh` (`~/.local`), `.deb`, and self-updating `AppImage` packages.  
**Assumed runtime:** Single-user Linux desktop (X11 or Wayland via XWayland, single or multi-monitor layouts with top/bottom panels, optional PortAudio/ALSA/PipeWire microphone streaming ~47 chunks/s at 48 kHz / `blocksize=1024`, optional trusted LAN Wi-Fi for phone control) targeting Debian 12/13, Ubuntu 22.04/24.04, Fedora, Arch, and generic x86_64 AppImage hosts.

**Verdict:** Round 1 (`I18N-01`, `HARDEN-01`–`HARDEN-04`, findings #1–#14) and Round 2 (`SPEECH-01` and `SPEECH-02`, findings #15–#19) are complete and pass all 90 tests and lint/metadata gates.  
**Lean Opportunity:** Completed in `HARDEN-04` (Round 1) and `SPEECH-02` (Round 2 #18–#19: deduplicated `word_index_for_block`, dropped redundant `seek_word` / double-seek plumbing and private widget-field writes in `app.py`, and removed unused `WordTracker.last_heard` and `SettingsDialog._dl_thread` fields).

---

## Architecture & Module Map

| Module / Path | Qt-Free | Responsibility & Key Contracts |
| :--- | :---: | :--- |
| `src/mirada/config.py` | Yes | XDG paths (`~/.config/mirada/{config.json,guion.md}`), `DEFAULTS`, `RANGES`, `sanitize()`, atomic `save_conf()`, `load_conf()`, `parse_sections()`, `reading_minutes()`. |
| `src/mirada/i18n.py` | Yes | Bilingual Spanish/English catalog (`LANGUAGES`, `LANG_CODES`, `TEXTS`, `tr()`). |
| `src/mirada/geometry.py` | Yes | Pure screen math (`top_panel_height()`, `notch_rect()`, `intersection_area()`, `fit_floating()`, `CAMERA_PRESETS`) on `(x, y, w, h)` tuples. |
| `src/mirada/audio.py` | Yes | Optional `numpy` + `sounddevice` import (`AUDIO_OK` fallback), `threshold_for()`, `sensitivity_for_threshold()`, P90 `calibrate()`, `rms_to_level()`, and `VoiceMeter` (PortAudio callback thread with optional lock-free non-blocking audio sink). |
| `src/mirada/aligner.py` | Yes | Pure-Python script tokenizer (`ScriptWord`, `normalize_word()`, `tokenize_script()`), fuzzy edit-similarity, and monotonic sliding-window `ScriptAligner` immune to stray/noise words. |
| `src/mirada/speech_models.py` | Yes | XDG data-dir model catalog (`MODELS` for `en`/`es` streaming Zipformer models), HTTPS + SHA-256 verified downloader with cancel/progress, and TarSlip-safe atomic extraction. |
| `src/mirada/speech.py` | Yes | Optional `sherpa_onnx` import (`SPEECH_OK` fallback) and `WordTracker` daemon worker consuming audio chunks from a bounded queue, decoding streaming ASR, and updating `ScriptAligner`. |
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

15. **[Resolved in `SPEECH-02`] Manual jumps and scrolls snap backward after any layout change in word mode** (`src/mirada/prompter.py:L242-L245`, `src/mirada/prompter.py:L317-L322`, `src/mirada/prompter.py:L412-L415`, `src/mirada/app.py:L325-L326`)
    - **What this is:** `Prompter.relayout()` recalculates `_target_offset` when the window resizes, changes font size (`+`/`-`), aligns the notch (`←`/`→`), toggles mode (`N`), or applies Settings.
    - **Problem:** `_sync_manual_offset()` stores the word *before* the jumped section or scrolled viewport in `_last_word_idx` (so the next spoken word matches). Any `relayout()` call before the user speaks sees `self.using_word_tracking() and self._last_word_idx >= 0` and overwrites `_target_offset` with `target_offset_for_word(self._last_word_idx)` — verified via offscreen repro where `jump_section(1)` (`offset = 965.0`, `_last_word_idx = 19`) followed by `move_camera(1)` eased 184 px backward to `780.8` (Section 1).
    - **Fix:** Track a boolean `self._following_word = False` on `Prompter`: set it `True` only when `tick()` adopts a spoken word from `tracker.word_index`, set it `False` in `_sync_manual_offset()`, and gate `relayout()`'s `_target_offset` recomputation on `self._following_word`. Add a regression test covering `jump_section()` followed by `move_camera()` and `change_font()`.
    - **If we skip it:** Adjusting notch alignment, font size, or window size after jumping to a section yanks the teleprompter back into the previous section.

16. **[Resolved in `SPEECH-02`] Repeated spaces, tabs, or emojis drift `word_y` onto the wrong lines** (`src/mirada/prompter.py:L184-L185`, `src/mirada/prompter.py:L228-L235`)
    - **What this is:** `Prompter.relayout()` maps each `ScriptWord` to its vertical pixel coordinate (`word_y`) inside Qt's wrapped `QTextDocument`.
    - **Problem:** `Prompter.build_doc()` renders script lines in HTML `<p>` tags, where Qt collapses consecutive spaces and tabs into a single space in `blk.text()`, and `QTextLayout.lineForTextPosition()` indexes UTF-16 code units (2 units per emoji), whereas `tokenize_script()` stores raw Python character offsets from `line.strip()`. Verified via offscreen repro: in a 40-word wrapped paragraph with double spaces after periods, words 35–38 all map to the last line (`1872.0` instead of `1680.0–1824.0`, up to 4 lines too low), and emoji-bearing paragraphs drift 2–3 lines too high.
    - **Fix:** In `Prompter.relayout()`, locate each `w.raw` sequentially inside `blk_text` using a per-block cursor (`pos = blk_text.find(w.raw, cursor)`) and convert `pos` to UTF-16 units (`len(blk_text[:pos].encode("utf-16-le")) // 2`) before calling `lineForTextPosition()`. Add a regression test asserting exact line Y for wrapped paragraphs with double spaces and emojis.
    - **If we skip it:** Pasted scripts with double spaces, tabs, or emojis scroll several lines ahead of or behind the speaker's actual line.

17. **[Resolved in `SPEECH-02`] Off-script speech makes `ScriptAligner.feed_partial()` fall behind live audio and stall `_state_lock`** (`src/mirada/aligner.py:L181-L193`, `src/mirada/speech.py:L276-L294`)
    - **What this is:** `WordTracker._worker` feeds cumulative ASR partial text into `ScriptAligner.feed_partial()` on every incoming audio chunk (~47 chunks/s at 48 kHz / `blocksize=1024`) while holding `self._state_lock`.
    - **Problem:** `_worker` invokes `feed_partial(text)` on every chunk even when `text` has not changed since the previous chunk, and `feed_partial()` rescans all unmatched tokens from `_utt_consumed + 1` to `len(tokens)` with pure-Python Levenshtein calls across up to 20 lookahead words. Verified via benchmark: with 60 unmatched off-script words (~20 s before `rule3_min_utterance_length`), 47 calls (1 s of audio) took **2.34 s** (`49.8 ms` per `21 ms` chunk) before ONNX decoding even runs — overflowing the 64-chunk audio queue and holding `_state_lock` for ~50 ms while `seek()`/`set_paused()` wait on the UI thread.
    - **Fix:** In `WordTracker._worker`, skip calling `aligner.feed_partial(text)` when `not endpoint` and `text == prev_text` (clearing `prev_text` on reset/endpoint); in `ScriptAligner.feed_partial()`, compute the exact unchanged prefix `full_common` against `self._utt_tokens` and start the scan at `max(self._utt_consumed, full_common) + 1` whenever `_utt_consumed` did not shrink. Add unit tests verifying unchanged/growing off-script partials avoid rescanning and still match once on-script speech resumes.
    - **If we skip it:** Talking off-script or answering a question drops live audio chunks and causes sluggish seek/pause responsiveness when returning to the script.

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

18. **[Resolved in `SPEECH-02`] Duplicate `word_index_for_block` helper and redundant `seek_word` / double-seek plumbing** (`src/mirada/aligner.py:L211-L216`, `src/mirada/prompter.py:L311-L315`, `src/mirada/prompter.py:L466-L472`, `src/mirada/app.py:L170-L244`, `src/mirada/app.py:L318-L326`)
    - **What this is:** Section-to-word lookup and manual-offset synchronization between `MainWindow` and `Prompter`.
    - **Problem:** `ScriptAligner.word_index_for_block()` (`aligner.py:L211-L216`) has zero callers in `src/`, while `Prompter._word_index_for_block()` (`prompter.py:L311-L315`) duplicates the exact same 5-line loop. Separately, pressing `V` triggers `tracker.seek()` twice (once inside `_configure_audio_tracking(..., seek_word=...)` via `_on_prompter_voice_toggled()` and again in `Prompter._sync_manual_offset()`), while `MainWindow.open_settings()` mutates private `prompter._target_offset` and `prompter._last_word_idx` fields directly.
    - **Fix:** Export one `word_index_for_block(words, block_index)` helper in `aligner.py` (used by `Prompter.jump_section` and delegated to by `ScriptAligner.word_index_for_block`), remove `seek_word` from `_configure_audio_tracking()`, and let `open_settings()` call `self.prompter._sync_manual_offset()` (or a public `sync_to_offset()`).
    - **If we skip it:** Sync fixes like #15 must be kept in lockstep across duplicate helpers and direct writes to private widget fields, and `V` needlessly resets the speech stream twice.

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

19. **[Resolved in `SPEECH-02`] Unused `WordTracker.last_heard` and `SettingsDialog._dl_thread` fields** (`src/mirada/speech.py:L55`, `L90`, `L130`, `L166`, `L291-L292`, `src/mirada/settings.py:L55`, `L355`, `L393`)
    - **What this is:** Instance attributes updated during speech decoding and model downloads.
    - **Problem:** `WordTracker.last_heard` is written in 5 places (`speech.py:L55, L90, L130, L166, L291-L292`) and never read anywhere in `src/`; `SettingsDialog._dl_thread` (`settings.py:L55, L355, L393`) is assigned and cleared without ever being read or joined.
    - **Fix:** Remove both dead fields and their assignments (along with the 3 `last_heard` assertions in `tests/test_speech.py`).
    - **If we skip it:** Minor unused state stays around to read and maintain.

*(2 smaller Round 1 notes — resolved in `HARDEN-04`: unused legacy constants `HELP`, `SAMPLE`, and `REMOTE_PAGE` had zero internal or packaging callers and were removed; `SettingsDialog` intentionally keeps `self._lang` fixed for the dialog lifetime so all labels, panel hints, and calibration messages stay in one consistent language until OK applies the new language.)*

---

### Not Checked

- Live `sherpa-onnx` runtime inference and ONNX model loading (`sherpa_onnx` is not installed in this environment; all `WordTracker` tests use fake recognizers).
- Live microphone capture, 3-second noise calibration, and switching microphones with different sample rates mid-stream on physical ALSA/PipeWire/JACK audio hardware.
- Downloading the live GitHub `k2-fsa/sherpa-onnx` release archives over the network to verify remote SHA-256 digests and real archive layouts.
- Interactive compositor behavior (`WindowStaysOnTopHint`, panel geometry changes, physical multi-monitor hotplug) on real GNOME/KDE/XFCE X11 and Wayland sessions.
- End-to-end Docker builds and container tests for `.deb` and `AppImage` (`packaging/build-deb.sh`, `packaging/build-appimage.sh`, `packaging/test/test-deb.sh`, `packaging/test/test-appimage.sh`) and `shellcheck` (not installed locally in this environment).

---

## Design Constraints

- **Base stack (always required):** Python 3.10+ stdlib, `PySide6-Essentials>=6.6`, `numpy>=1.24`, `sounddevice>=0.4.6`. Base Mirada must run, lint, and pass tests without optional extras installed.
- **Optional Speech stack (Round 2 `SPEECH-01`, user-approved 2026-12-01):** `[project.optional-dependencies] speech = ["sherpa-onnx>=1.12"]` (Apache-2.0, prebuilt `manylinux2014_x86_64` wheels for Python 3.10–3.15, zero transitive Python deps outside `sherpa-onnx-core`). Imported lazily/optionally (`SPEECH_OK = False` fallback); language models are downloaded on demand to `$XDG_DATA_HOME/mirada/models/` (never bundled inside the Python package or git repo).
- Preserve Qt-free purity of `config.py`, `audio.py`, `geometry.py`, `i18n.py`, `aligner.py`, `speech_models.py`, and `speech.py`.
- Keep existing `~/.config/mirada/config.json` and `~/.config/mirada/guion.md` files fully backward-compatible on upgrade (`voice_mode` defaults to `"volume"` and `speech_lang` defaults to `"auto"`).
- Implement **one milestone per session**, stopping at each milestone boundary after full verification.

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

---

## Round 2 — Offline Word-Tracking Teleprompter (`SPEECH-01`–`SPEECH-02`)

| Priority | ID | Work Package | Findings Covered | Effort | Status | Branch |
| :---: | :---: | :--- | :---: | :---: | :---: | :--- |
| **1** | **SPEECH-01** | **Offline Streaming Word-Tracking & Script Alignment (`sherpa-onnx`)** | — | L | `COMPLETED` | `feat/SPEECH-01-word-tracking` |
| **2** | **SPEECH-02** | **Word-Tracking Layout, Alignment Performance & Cleanup Hardening** | #15, #16, #17, #18, #19 | M | `COMPLETED` | `fix/SPEECH-02-word-tracking-hardening` |

### Intent, Goals & Non-Goals
- **Why:** Volume-only voice tracking (`VoiceMeter`) advances the teleprompter on any loud sound — keyboard typing, coughs, animal noises (e.g. roosters), or off-script chatter — and forces a rigid `px/s` scroll speed.
- **Goals:**
  1. Advance the teleprompter **only when spoken words match upcoming words in the script**, tracking the speaker's actual position smoothly at their natural pace.
  2. Run **100% locally and offline** on CPU via optional `sherpa-onnx` streaming Zipformer models for English (`en`) and Spanish (`es`), never sending audio over the network.
  3. Keep the existing volume mode (`"volume"`) and fixed-speed scrolling completely intact as defaults and automatic fallbacks when `sherpa-onnx` or a language model is absent.
  4. Provide clean in-app model management in `SettingsDialog` (download with live progress & cancel, SHA-256 verification, delete) and live settings reconfiguration while the prompter is open.
- **Non-Goals / Anti-Goals:**
  - No cloud speech APIs or network calls during prompter playback.
  - No bundling 50–120 MB ONNX models inside git, wheels, `.deb`, or `AppImage` (packaging script changes for bundling `sherpa-onnx` are deferred to a separate follow-up).
  - No blocking calls or ONNX inference inside PortAudio's `_cb()` thread.
  - No jumping far ahead on a single stray/short word or jittering backward on minor repetitions.

### Specification Details

1. **Configuration (`src/mirada/config.py`)**
   - Add to `DEFAULTS`:
     - `"voice_mode": "volume"` — validated against `VOICE_MODES = ("volume", "words")`.
     - `"speech_lang": "auto"` — validated against `SPEECH_LANGS = ("auto", "en", "es")`.
   - Invalid types or unknown values fall back to `DEFAULTS` in `sanitize()`, preserving full backward compatibility with `v0.5.0` `config.json`.

2. **Script Tokenization & Sliding-Window Alignment (`src/mirada/aligner.py`, Qt-free)**
   - `normalize_word(word: str) -> str`: Unicode NFKD diacritic stripping (`áéíóúñü` → `aeiounu`), lowercase, strip apostrophes (`I'm` → `im`), strip surrounding non-alphanumeric punctuation, return `""` if empty.
   - `tokenize_script(text: str) -> list[ScriptWord]`: iterates `enumerate(text.splitlines())`, strips each line (`s = line.strip()`) to match `Prompter.build_doc()` block indices (`block_index`) and `block.text()` character spans (`char_start`, `char_end`). Skips empty lines and `#` heading lines. Splits tokens on whitespace and hyphen/dash separators (`-`, `–`, `—`) so hyphenated words align with multi-word ASR output.
   - `word_similarity(a: str, b: str) -> float`: `1.0` on exact match; `0.0` if either empty or if `min(len(a), len(b)) <= 3` and `a != b`; otherwise `1.0 - levenshtein(a, b) / max(len(a), len(b))`.
   - `ScriptAligner(words: list[ScriptWord], lookahead: int = 20)`:
     - Tracks monotonic `cursor: int` (starts at `-1`, meaning before word `0`).
     - `feed_partial(text: str) -> int | None`: normalizes incoming cumulative utterance text, inspects only words beyond already-consumed utterance prefix, and advances `cursor` only when confidence rules pass:
       - **Near match (`cursor + 1 .. cursor + 3`):** accepts either a single strong word match (`len(script_word) >= 4` and `similarity >= 0.75`) OR a 2-word ordered match (`similarity >= 0.75` for each, with exact match for `<= 3`-char words) within a 2-word span. (Prevents single short noise hallucinations like `"a"`, `"oh"`, `"the"` from advancing.)
       - **Skip-ahead match (`cursor + 4 .. cursor + lookahead`):** requires at least **2 ordered matching words** from the recent utterance tail (span `<= 3` words in the script, ending at target `idx`), with at least one word of length `>= 4` (or 3 consecutive short words). Bridges dropped/skipped words and numerals without false jumps.
       - Never moves `cursor` backward during speech.
     - `commit_endpoint(text: str) -> int | None`: runs a final `feed_partial(text)` and resets utterance-local tracking while retaining `cursor`.
     - `seek(word_index: int) -> None`: clamps to `[-1, len(words) - 1]`, updates `cursor`, and clears utterance-local tracking.
     - `word_index_for_block(block_index: int) -> int`: returns the `cursor` value right before the first spoken word at or after `block_index` (`first_idx - 1`, or `-1` if at start).

3. **Model Catalog & Secure Downloader (`src/mirada/speech_models.py`, Qt-free)**
   - Storage root: `models_dir() -> Path` = `Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "mirada" / "models"`.
   - `MODELS: dict[str, ModelSpec]` (verified `k2-fsa/sherpa-onnx` `asr-models` release archives):
     - `"en"`: `sherpa-onnx-streaming-zipformer-en-kroko-2025-08-06` (`55 MB`, `model_type="zipformer2"`, `encoder.onnx`, `decoder.onnx`, `joiner.onnx`, `tokens.txt`, SHA-256 `c8676e5ff9ac2a85296e53ee0fd4d5fb1db6770e7a7647166eeafe349ade6834`).
     - `"es"`: `sherpa-onnx-streaming-zipformer-es-kroko-2025-08-06` (`119 MB`, `model_type="zipformer2"`, `encoder.onnx`, `decoder.onnx`, `joiner.onnx`, `tokens.txt`, SHA-256 `31b2230a95d23290b308b393da930015a4b2105cb3abb9367aed35f7fcf29cf1`).
   - `resolve_speech_lang(speech_lang: str, ui_lang: str) -> str`: `"en"` if resolved language is `"en"`, else `"es"`.
   - `is_model_installed(lang: str) -> bool`, `delete_model(lang: str) -> None`.
   - `safe_extract_tar(archive: Path, dest: Path) -> None`: Python 3.10+ safe tar.bz2 extraction allowing only regular files and directories whose resolved paths stay strictly inside `dest.resolve()`.
   - `download_model(lang: str, on_progress=None, cancel=None) -> Path`: HTTPS-only streaming download to `.tar.bz2.tmp`, live progress callback `(downloaded_bytes, total_bytes)`, cooperative `threading.Event` cancellation (`DownloadCancelled`), strict SHA-256 verification, `safe_extract_tar` to temp directory, atomic move into `model_path(lang)`, and guaranteed temp cleanup in `finally`.

4. **Streaming Audio Pipeline & `WordTracker` (`src/mirada/audio.py`, `src/mirada/speech.py`, Qt-free)**
   - `VoiceMeter` (`audio.py`): records `self.samplerate` (from `stream.samplerate`, default `16000`) and adds `set_audio_sink(sink)` with lock-free snapshot in `_cb()`, copying mono `float32` frame `indata[:, 0].copy()` to `sink(frame, self.samplerate)`. Zero change to existing RMS/calibration behavior.
   - `WordTracker` (`speech.py`):
     - Optional `import sherpa_onnx` setting `SPEECH_OK` / `SPEECH_ERR`.
     - Bounded `queue.Queue(maxsize=64)`; `push_audio(samples, samplerate)` uses `put_nowait()` and drops on `queue.Full`.
     - Caches loaded `OnlineRecognizer` keyed by `(lang, model_dir)` across prompter open/close cycles; releases on language switch or `shutdown()`.
     - Daemon worker thread consumes audio frames: when paused, drains frames without decoding and resets stream on resume; when active, calls `stream.accept_waveform(samplerate, samples)` (leveraging `sherpa-onnx`'s built-in linear resampler for 44.1/48 kHz mics), runs `while recognizer.is_ready(stream): recognizer.decode_stream(stream)`, feeds `recognizer.get_result(stream)` to `ScriptAligner`, and resets stream on `recognizer.is_endpoint(stream)`.
     - Thread-safe `seek(word_index)` sets a pending stream-reset flag processed exclusively by the worker thread (never racing on the C++ `OnlineStream`).

5. **Prompter Smooth Word-Following (`src/mirada/prompter.py`)**
   - `Prompter(conf, text, voice, tracker=None)`: backward-compatible optional `tracker` argument.
   - `build_doc()` builds `self.words = tokenize_script(self.text)`; `relayout()` computes `self.word_y: list[float]` via `QTextBlock.layout().lineForTextPosition(word.char_start)` + `blockBoundingRect(block).top()`.
   - `using_word_tracking() -> bool`: True when `conf["voice"]`, `conf["voice_mode"] == "words"`, `voice.stream is not None`, and `tracker is not None and tracker.active`.
   - `target_offset_for_word(idx: int) -> float`: clamps `word_y[idx] - text_rect().height() * 0.22` to `[0.0, max_offset()]`.
   - `tick()`: syncs pause/countdown/hover state to `tracker.set_paused(...)`; when `using_word_tracking()`, polls `tracker.word_index`, updates `self._target_offset`, and eases `self.offset` smoothly (`1 - exp(-8 * dt)`, snapping within `0.5 px`), dropping timer to `FPS_VOICE` when settled and running at `FPS_MOVING` while easing.
   - Manual overrides (`restart()`, `jump_section()`, `wheelEvent()`, `handle_remote("fwd"|"back")`) update `self._target_offset = self.offset` and call `tracker.seek(...)` to the word corresponding to the new viewport position.
   - `paintEvent()` renders localized `prompter.status_words` cleanly when word-tracking is active.

6. **Settings UI, MainWindow & Bilingual i18n (`src/mirada/settings.py`, `src/mirada/app.py`, `src/mirada/i18n.py`)**
   - `SettingsDialog`: adds `voice_mode` selector (`volume` / `words`), `speech_lang` selector (`auto` / `es` / `en`), and model management row (status label + Download / Cancel / Delete button backed by a background thread and Qt signals; cancels cleanly on dialog close). Disables volume sensitivity/calibration controls when `voice_mode == "words"` (keeping values preserved).
   - `MainWindow`: owns `self.word_tracker = WordTracker()`; configures mic + `WordTracker` + audio sink in `_configure_audio_tracking()` for both `start_prompter()` and live `open_settings()`, falling back cleanly to volume mode with localized `status.words_fallback` when `sherpa-onnx` or the model is missing; stops on `on_prompter_closed()` and shuts down on `closeEvent()`.
   - `i18n.py`: full Spanish & English translations with placeholder parity.
   - `pyproject.toml` & `install.sh` & docs: add `[project.optional-dependencies] speech = ["sherpa-onnx>=1.12"]`, optional `--speech` flag in `install.sh`, and update `README.md`, `README.en.md`, `CONTRIBUTING.md`, and `CHANGELOG.md`.

### SPEECH-01 Checklist
- [x] Add `voice_mode` and `speech_lang` to `src/mirada/config.py` + `speech` optional extra to `pyproject.toml`, with unit tests.
- [x] Implement Qt-free `src/mirada/aligner.py` (`ScriptWord`, `normalize_word`, `tokenize_script`, `word_similarity`, `ScriptAligner`) with comprehensive unit tests (including noise/chicken/keyboard rejection, Spanish accents, skips, partials, endpoints, and seeks).
- [x] Implement Qt-free `src/mirada/speech_models.py` (catalog, XDG storage, HTTPS/SHA-256 download, TarSlip-safe extraction, cancel/delete) with unit tests.
- [x] Add lock-free audio sink to `VoiceMeter` (`src/mirada/audio.py`) and implement Qt-free `src/mirada/speech.py` (`WordTracker` with bounded queue, cached recognizer, pause/seek thread safety) with unit tests.
- [x] Wire word-to-Y mapping, smooth easing, manual seek sync, and status rendering into `src/mirada/prompter.py` with offscreen GUI smoke tests.
- [x] Wire `SettingsDialog` (mode/language pickers + async model download/cancel/delete), `MainWindow` live tracking/fallback lifecycle, and bilingual `i18n.py` strings with GUI smoke tests.
- [x] Update `install.sh` (`--speech` option), `README.md`, `README.en.md`, `CONTRIBUTING.md`, `CHANGELOG.md`, `SPEC.md`, and `PROGRESS.md`; run full verification (`ruff check .`, `QT_QPA_PLATFORM=offscreen pytest -v` [`86 passed`], `PYTHONPATH="src" pytest -v` [`59 passed, 2 skipped`], `desktop-file-validate`, `appstreamcli validate --no-net`, `bash -n install.sh`, Qt-free import check).

### SPEECH-02: Word-Tracking Layout, Alignment Performance & Cleanup Hardening
- [x] Add `self._following_word` state on `Prompter` (`src/mirada/prompter.py`) so `relayout()` only recomputes `_target_offset` from `_last_word_idx` when actively following spoken words (fixing snap-back after `jump_section()`, `wheelEvent()`, remote `fwd`/`back`, or live settings sync) (#15).
- [x] Map `word_y` in `Prompter.relayout()` (`src/mirada/prompter.py`) by sequentially finding each `w.raw` inside collapsed `blk.text()` and converting to UTF-16 code units before calling `lineForTextPosition()`, fixing line drift on repeated spaces, tabs, and emojis (#16).
- [x] Eliminate off-script real-time stalls by skipping unchanged partials in `WordTracker._worker` (`src/mirada/speech.py`) and advancing `ScriptAligner.feed_partial()` (`src/mirada/aligner.py`) past already-checked identical prefixes (`max(self._utt_consumed, full_common) + 1`) (#17).
- [x] Deduplicate `word_index_for_block` into a single helper in `src/mirada/aligner.py`, remove redundant `seek_word` / double-seek plumbing from `MainWindow._configure_audio_tracking()` and `_on_prompter_voice_toggled()`, and replace direct writes to `prompter._target_offset` / `_last_word_idx` in `open_settings()` with `Prompter`'s `sync_to_offset()` method (#18).
- [x] Remove unused `WordTracker.last_heard` (`src/mirada/speech.py`) and `SettingsDialog._dl_thread` (`src/mirada/settings.py`) fields and update affected assertions in `tests/test_speech.py` (#19).
- [x] Add regression tests covering manual jump/scroll + `relayout()` (`move_camera`, `change_font`), wrapped paragraphs with double spaces and emojis, and off-script partial alignment performance/correctness; run full verification (`ruff check .`, `QT_QPA_PLATFORM=offscreen pytest -v` [`90 passed`], `PYTHONPATH="src" pytest -v` [`61 passed, 2 skipped`], Qt-free import check, `desktop-file-validate`, `appstreamcli validate --no-net`) and commit on `fix/SPEECH-02-word-tracking-hardening`.
