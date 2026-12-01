# Offline Word-Tracking Teleprompter (`SPEECH-01`) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add local, offline word-tracking mode to Mirada so the teleprompter scrolls smoothly in sync with spoken script words and ignores non-speech noises (keyboard typing, animal sounds) and off-script chatter.

**Architecture:** Split the feature across three new Qt-free core modules — `aligner.py` (script tokenization + monotonic sliding-window fuzzy matcher), `speech_models.py` (XDG catalog + HTTPS/SHA-256/TarSlip-safe on-demand model downloader), and `speech.py` (`WordTracker` background streaming worker wrapping optional `sherpa_onnx.OnlineRecognizer`) — fed by a lock-free non-blocking audio sink in `VoiceMeter`. `Prompter` maps each spoken word to its exact `QTextDocument` Y-coordinate and smoothly eases `offset` toward the active word, while `SettingsDialog` and `MainWindow` manage mode/language selection, async model downloads, live reconfiguration, and honest fallback to volume/fixed-speed scrolling.

**Tech Stack:** Python 3.10+, PySide6-Essentials>=6.6, NumPy>=1.24, sounddevice>=0.4.6, optional `sherpa-onnx>=1.12` (`[project.optional-dependencies] speech`), pytest>=8, ruff>=0.6.

**Spec:** [`SPEC.md`](../../../SPEC.md) (Round 2 — `SPEECH-01`) and [`AGENTS.md`](../../../AGENTS.md).

## Global Constraints

- Implement on a dedicated branch `feat/SPEECH-01-word-tracking`; stop at the `SPEECH-01` milestone boundary.
- Base stack stays unchanged (`PySide6-Essentials>=6.6`, `numpy>=1.24`, `sounddevice>=0.4.6`); `sherpa-onnx>=1.12` is optional under `[project.optional-dependencies] speech` and imported lazily (`SPEECH_OK = False` fallback).
- Keep `src/mirada/config.py`, `src/mirada/audio.py`, `src/mirada/geometry.py`, `src/mirada/i18n.py`, `src/mirada/aligner.py`, `src/mirada/speech_models.py`, and `src/mirada/speech.py` strictly free of `PySide6` imports.
- `VoiceMeter._cb()` runs on the PortAudio callback thread: never block, never run ONNX inference in `_cb()`, and snapshot `_audio_sink` locally before non-blocking `put_nowait()`.
- Keep existing `config.json` files backward-compatible (`voice_mode="volume"`, `speech_lang="auto"` defaults) and preserve `0600` atomic `save_conf()`, existing `HOLD_SECONDS`/`threshold_for()`/`calibrate()` behavior, and bilingual `(es, en)` i18n `{placeholder}` parity.
- Model downloads must enforce HTTPS, verify pinned SHA-256 digests, reject TarSlip/symlinks/special files on Python 3.10–3.14, and install atomically under `$XDG_DATA_HOME/mirada/models/`.
- Lint target `py310`, max line length 120 (`ruff check .` 0 errors); headless test suite (`QT_QPA_PLATFORM=offscreen pytest -v`) must maintain 0 failures across all 58 baseline tests plus all new tests.

## Review Focus

1. **Stray short words, noise hallucinations, and repeated phrases in the lookahead window:** A chicken squawk, keyboard click, or short filler (`"the"`, `"a"`, `"oh"`) must never advance the script, and repeated words/phrases inside the 20-word window must match the earliest position rather than leaping ahead. *(Pinned in Task 2.)*
2. **Indented lines, `#` headings, blank lines, punctuation/accents, and empty/heading-only scripts:** Word character offsets must match `QTextDocument` blocks built from `line.strip()`, and scripts with zero spoken words must never raise `IndexError` in aligner or prompter. *(Pinned in Tasks 2 and 5.)*
3. **Corrupt, non-HTTPS, cancelled, or TarSlip/symlink model archives:** Failed or cancelled downloads must clean up all `.tmp` artifacts and never overwrite or corrupt an existing installed model. *(Pinned in Task 3.)*
4. **Speaking during countdown/pause/hover and calling `seek()` mid-utterance:** Paused frames must be drained without decoding, and stream resets on resume or `seek()` must happen exclusively on the worker thread so stale speech never jumps the cursor or races the C++ `OnlineStream`. *(Pinned in Task 4.)*
5. **Missing `sherpa-onnx`/model fallback, live mode switching, and closing Settings mid-download:** Opening or toggling into `"words"` mode without the engine/model must honestly fall back to volume mode with localized status feedback, and closing `SettingsDialog` mid-download must cancel cleanly without touching destroyed widgets. *(Pinned in Task 6.)*

## File Structure

| File | Action | Responsibility |
| :--- | :---: | :--- |
| `pyproject.toml` | Modify | Add `[project.optional-dependencies] speech = ["sherpa-onnx>=1.12"]`. |
| `src/mirada/config.py` | Modify | Add `VOICE_MODES`, `SPEECH_LANGS`, `DEFAULTS["voice_mode"]`, `DEFAULTS["speech_lang"]`, and validation in `sanitize()`. |
| `src/mirada/aligner.py` | Create | Qt-free `ScriptWord`, `normalize_word()`, `tokenize_script()`, `word_similarity()`, and monotonic `ScriptAligner`. |
| `src/mirada/speech_models.py` | Create | Qt-free `ModelSpec`, `MODELS` (`en`/`es` Kroko Zipformer), XDG paths, `resolve_speech_lang()`, `is_model_installed()`, `delete_model()`, `safe_extract_tar()`, and `download_model()`. |
| `src/mirada/audio.py` | Modify | Track `VoiceMeter.samplerate` and add lock-free `set_audio_sink()` forwarding mono `float32` copies from `_cb()`. |
| `src/mirada/speech.py` | Create | Qt-free optional `sherpa_onnx` import (`SPEECH_OK`) and `WordTracker` daemon worker with bounded queue, recognizer caching, pause draining, and thread-safe seek. |
| `src/mirada/i18n.py` | Modify | Bilingual `(es, en)` strings for word mode, speech language, model download/status/errors, fallback notice, and prompter indicator. |
| `src/mirada/prompter.py` | Modify | Word-to-Y `QTextDocument` mapping, `using_word_tracking()`, smooth exponential easing, manual seek sync, `voice_toggled` signal, and `· words` status label. |
| `src/mirada/settings.py` | Modify | Voice mode & speech language selectors, async model download/cancel/delete UI with signals, and volume-control dimming in words mode. |
| `src/mirada/app.py` | Modify | Own `WordTracker`, unify mic + tracker lifecycle in `_configure_audio_tracking()`, handle fallback/live settings/`Key_V`/shutdown. |
| `install.sh`, `README*.md`, `CONTRIBUTING.md`, `CHANGELOG.md`, `SPEC.md`, `PROGRESS.md` | Modify | Add `--speech` installer flag, update bilingual docs/changelog, and record milestone completion. |
| `tests/test_aligner.py`, `tests/test_speech_models.py`, `tests/test_speech.py`, `tests/test_config.py`, `tests/test_audio.py`, `tests/test_gui_smoke.py` | Create / Modify | Unit and offscreen GUI smoke tests covering all tasks and Review Focus items. |

---

### Task 1: Config Schema (`voice_mode`, `speech_lang`) & Optional `[speech]` Extra

**Files:**
- Modify: `pyproject.toml:30-32`
- Modify: `src/mirada/config.py:41-46,66-70,104-110`
- Test: `tests/test_config.py`

**Interfaces:**
- Consumes: `src/mirada/config.py:DEFAULTS`, `sanitize()`
- Produces: `VOICE_MODES = ("volume", "words")`, `SPEECH_LANGS = ("auto", "en", "es")`, `DEFAULTS["voice_mode"] = "volume"`, `DEFAULTS["speech_lang"] = "auto"`

- [ ] **Step 1: Create feature branch `feat/SPEECH-01-word-tracking` and commit approved spec/plan**

Run: `git checkout -b feat/SPEECH-01-word-tracking && git add AGENTS.md SPEC.md docs/superpowers/plans/2026-12-01-word-tracking.md && git commit -m "docs(spec): specify Round 2 SPEECH-01 offline word-tracking and plan"`
Expected: New branch `feat/SPEECH-01-word-tracking` with the approved spec, agent rules, and plan committed cleanly.

- [ ] **Step 2: Write the failing test in `tests/test_config.py`**

```python
def test_voice_mode_and_speech_lang_validated():
    from mirada.config import SPEECH_LANGS, VOICE_MODES

    assert VOICE_MODES == ("volume", "words")
    assert SPEECH_LANGS == ("auto", "en", "es")
    assert sanitize({})["voice_mode"] == "volume"
    assert sanitize({})["speech_lang"] == "auto"
    assert sanitize({"voice_mode": "words", "speech_lang": "en"})["voice_mode"] == "words"
    assert sanitize({"voice_mode": "words", "speech_lang": "es"})["speech_lang"] == "es"
    for bad in ("magic", 123, None, True):
        c = sanitize({"voice_mode": bad, "speech_lang": bad})
        assert c["voice_mode"] == "volume"
        assert c["speech_lang"] == "auto"
```

- [ ] **Step 3: Run test to verify it fails**

Run: `PYTHONPATH="src:$HOME/.local/share/mirada/venv/lib/python3.14/site-packages" pytest tests/test_config.py::test_voice_mode_and_speech_lang_validated -v`
Expected: FAIL with `ImportError` (`SPEECH_LANGS` / `VOICE_MODES` not defined).

- [ ] **Step 4: Update `src/mirada/config.py` and `pyproject.toml`**

In `src/mirada/config.py`:
- Add `"voice_mode": "volume"` and `"speech_lang": "auto"` to `DEFAULTS`.
- Define `VOICE_MODES = ("volume", "words")` and `SPEECH_LANGS = ("auto", "en", "es")` next to `PANEL_MODES`.
- In `sanitize()`, reset `conf["voice_mode"]` to `DEFAULTS["voice_mode"]` if not in `VOICE_MODES`, and `conf["speech_lang"]` to `DEFAULTS["speech_lang"]` if not in `SPEECH_LANGS`.

In `pyproject.toml`:
- Under `[project.optional-dependencies]`, add `speech = ["sherpa-onnx>=1.12"]`.

- [ ] **Step 5: Run tests and lint**

Run: `ruff check . && PYTHONPATH="src:$HOME/.local/share/mirada/venv/lib/python3.14/site-packages" pytest tests/test_config.py -v`
Expected: `ruff check .` 0 errors; all `tests/test_config.py` tests PASS.

- [ ] **Step 6: Commit**

```bash
git add pyproject.toml src/mirada/config.py tests/test_config.py
git commit -m "feat(config): add voice_mode, speech_lang settings and optional speech extra"
```

---

### Task 2: Qt-Free Script Tokenizer & Sliding-Window Word Aligner

**Files:**
- Create: `src/mirada/aligner.py`
- Create: `tests/test_aligner.py`

**Interfaces:**
- Consumes: Python stdlib only (`dataclasses`, `re`, `unicodedata`) — zero `PySide6` imports.
- Produces:
  - `@dataclass(frozen=True) class ScriptWord(index: int, raw: str, norm: str, block_index: int, char_start: int, char_end: int)`
  - `normalize_word(word: str) -> str`
  - `tokenize_script(text: str) -> list[ScriptWord]`
  - `word_similarity(a: str, b: str) -> float`
  - `class ScriptAligner(words: list[ScriptWord], lookahead: int = 20)` with `.cursor: int`, `.feed_partial(text: str) -> int | None`, `.commit_endpoint(text: str) -> int | None`, `.seek(word_index: int) -> None`, `.word_index_for_block(block_index: int) -> int`

- [ ] **Step 1: Write the failing unit tests in `tests/test_aligner.py`**

Include tests covering:
- `test_normalize_word_folds_accents_punctuation_and_apostrophes`: `"¿Están?" -> "estan"`, `"niño," -> "nino"`, `"I'm" -> "im"`, `"..." -> ""`.
- `test_tokenize_matches_stripped_block_offsets_and_skips_headings` *(Review Focus #2)*: script with `# Opening`, leading spaces `"   Hello, well-known world! "`, blank line, `# Closing`, `"¡Gracias!"` verifies `block_index`, `char_start`/`char_end` slice `line.strip()` to the exact `raw` token, headings are excluded, hyphens split into two tokens (`"well"`, `"known"`), and heading-only/empty scripts return `[]`.
- `test_word_similarity_rules`: exact match `1.0`; short words (`len <= 3`) require exact match (`word_similarity("the", "tho") == 0.0`); 4+ char single-edit typo `"hablas"` vs `"habla"` >= `0.75`.
- `test_aligner_advances_monotonically_on_partials_and_endpoints`: streaming cumulative partials (`"hello"`, `"hello every"`, `"hello everyone thanks"`, endpoint reset, next utterance `"today im going to show you"`) advances `cursor` cleanly without going backward.
- `test_aligner_ignores_noise_and_does_not_leap_to_duplicate_words` *(Review Focus #1)*: script containing repeated short words (`"the"`, `"to"`) and a repeated phrase later in the 20-word window; feeding `"oh"`, `"a"`, `"the"`, `"cock a doodle doo"`, `"clack clack"`, and off-script chatter leaves `cursor == -1`; then speaking the opening phrase matches the earliest occurrence, not the later duplicate.
- `test_aligner_bridges_skipped_words_and_numerals`: skipping 2–3 words or a numeral (`"calibrate with 3 seconds of silence"` spoken as `"calibrate with three seconds of silence"`) advances accurately once 2 ordered words match within the lookahead window.
- `test_aligner_seek_and_word_index_for_block`: `seek()` clamps to `[-1, len(words)-1]`, clears utterance state, and `word_index_for_block()` returns `first_word_index - 1` for a section block (and `-1` for empty scripts).

- [ ] **Step 2: Run tests to verify they fail**

Run: `PYTHONPATH="src" pytest tests/test_aligner.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'mirada.aligner'`.

- [ ] **Step 3: Implement `src/mirada/aligner.py`**

Implement the exact public API above with:
- `normalize_word`: `unicodedata.normalize("NFKD", word)`, drop combining marks (`Mn`), lowercase, strip `'`/`’`, regex-extract alphanumeric run (`re.sub(r"[^a-z0-9]+", "", ...)`).
- `tokenize_script`: split each `line.strip()` (skipping empty and `#`-prefixed lines) using `re.finditer(r"[^\s\-–—]+", stripped)` so `char_start`/`char_end` match `QTextBlock.text()`.
- `_levenshtein(a: str, b: str) -> int`: standard two-row DP edit distance; `word_similarity` returns `1.0` if `a == b`, `0.0` if empty or `min(len(a), len(b)) <= 3`, else `1.0 - dist / max(len(a), len(b))`.
- `ScriptAligner`:
  - Tracks `self.cursor = -1`, `self._utt_tokens: list[str] = []`, and `self._utt_consumed = 0` (index of last matched utterance token).
  - Matching rule in `feed_partial(text)`: tokenize `text` with `normalize_word` (filtering empty). Examine newly added suffix tokens `tokens[self._utt_consumed:]` (keeping up to 1 token of context before `_utt_consumed` for bigrams).
  - Search candidate target `idx` in ascending order (`earliest first`, preventing leaps to duplicates):
    1. **Near window (`cursor + 1 .. cursor + 3`):** advance to `idx` if either (a) a newly spoken token has `len(words[idx].norm) >= 4` and `word_similarity(tok, words[idx].norm) >= 0.75`, OR (b) two consecutive spoken tokens `(t0, t1)` match `(words[p0].norm, words[idx].norm)` with `p0 in range(max(0, idx - 2), idx)` and similarity `>= 0.75`.
    2. **Skip-ahead window (`cursor + 4 .. min(len(words) - 1, cursor + lookahead)`):** advance to `idx` only when at least 2 ordered spoken tokens within the last 4 tokens match script indices `p0 < idx` with `idx - p0 <= 3` and `similarity >= 0.75`, AND at least one of the matched script words has `len >= 4` (or 3 ordered tokens match within span `<= 4`).
  - On match, set `self.cursor = best_idx` and advance `self._utt_consumed` past the matching spoken token, returning `self.cursor` (or `None` if unchanged).
  - `commit_endpoint(text)` calls `feed_partial(text)` then resets `self._utt_tokens = []` and `self._utt_consumed = 0`.
  - `seek(word_index)` clamps `self.cursor = max(-1, min(len(self.words) - 1, int(word_index)))` and resets utterance state.

- [ ] **Step 4: Run tests, lint, and Qt-free check**

Run: `ruff check . && PYTHONPATH="src" pytest tests/test_aligner.py -v && PYTHONPATH="src" python3 -c "import sys, mirada.aligner; assert not any(m.startswith('PySide6') for m in sys.modules)"`
Expected: 0 ruff errors, all `test_aligner.py` tests PASS, Qt-free check exits 0.

- [ ] **Step 5: Commit**

```bash
git add src/mirada/aligner.py tests/test_aligner.py
git commit -m "feat(speech): add Qt-free script tokenizer and sliding-window word aligner"
```

---

### Task 3: Qt-Free Speech Model Catalog & Secure Downloader

**Files:**
- Create: `src/mirada/speech_models.py`
- Create: `tests/test_speech_models.py`

**Interfaces:**
- Consumes: Python stdlib only (`dataclasses`, `hashlib`, `os`, `shutil`, `tarfile`, `threading`, `urllib.request`, `pathlib`) — zero `PySide6` imports.
- Produces:
  - `class DownloadCancelled(Exception)`
  - `@dataclass(frozen=True) class ModelSpec(lang, id, name, url, sha256, size_mb, model_type, encoder, decoder, joiner, tokens)`
  - `MODELS: dict[str, ModelSpec]` (`"en"` and `"es"` Kroko streaming Zipformer models with pinned SHA-256)
  - `models_dir() -> Path`
  - `resolve_speech_lang(speech_lang: str, ui_lang: str) -> str`
  - `model_path(lang: str) -> Path`
  - `is_model_installed(lang: str) -> bool`
  - `delete_model(lang: str) -> None`
  - `safe_extract_tar(archive: Path, dest: Path) -> None`
  - `download_model(lang: str, on_progress: Callable[[int, int], None] | None = None, cancel: threading.Event | None = None) -> Path`

- [ ] **Step 1: Write the failing unit tests in `tests/test_speech_models.py`**

Include tests covering:
- `test_catalog_and_lang_resolution`: `MODELS` has `"en"` and `"es"` with `https://` URLs and 64-char hex SHA-256 digests; `resolve_speech_lang("auto", "en") == "en"`, `resolve_speech_lang("auto", "es") == "es"`, `resolve_speech_lang("en", "es") == "en"`, `resolve_speech_lang("unknown", "en") == "en"`.
- `test_download_extract_install_and_delete(tmp_path, monkeypatch)`: create a real `.tar.bz2` containing `<spec.id>/{encoder.onnx,decoder.onnx,joiner.onnx,tokens.txt}`, patch `XDG_DATA_HOME`, `MODELS["en"]` SHA-256, and `urllib.request.urlopen` with an in-memory streaming response; verify progress callback receives increasing `(done, total)`, `is_model_installed("en")` becomes `True`, no `.tmp` files remain, and `delete_model("en")` removes it cleanly.
- `test_download_rejects_bad_sha256_cancel_and_tarslip_without_leftovers(tmp_path, monkeypatch)` *(Review Focus #3)*:
  1. Non-HTTPS URL raises `ValueError`.
  2. SHA-256 mismatch raises `ValueError`, deletes temp archive, leaves `is_model_installed("en") is False` (and preserves an existing pre-installed model untouched if re-downloading).
  3. Pre-set / mid-stream `cancel.set()` raises `DownloadCancelled` and removes `.tmp` files.
  4. Crafted `.tar.bz2` archives containing `../escape.txt`, `/etc/passwd`, or a symlink member are rejected by `safe_extract_tar()` with `ValueError`, writing zero files outside `dest`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `PYTHONPATH="src" pytest tests/test_speech_models.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'mirada.speech_models'`.

- [ ] **Step 3: Implement `src/mirada/speech_models.py`**

Pin the verified `k2-fsa/sherpa-onnx` `asr-models` specs from `SPEC.md`:
- `"en"`: `id="sherpa-onnx-streaming-zipformer-en-kroko-2025-08-06"`, `size_mb=55`, `sha256="c8676e5ff9ac2a85296e53ee0fd4d5fb1db6770e7a7647166eeafe349ade6834"`
- `"es"`: `id="sherpa-onnx-streaming-zipformer-es-kroko-2025-08-06"`, `size_mb=119`, `sha256="31b2230a95d23290b308b393da930015a4b2105cb3abb9367aed35f7fcf29cf1"`
- `safe_extract_tar`: iterate `tf.getmembers()`; reject `m.issym()`, `m.islnk()`, `m.isdev()`, `m.isfifo()`, absolute names, or any `..` component; verify `(dest_resolved / m.name).resolve().is_relative_to(dest_resolved)`; copy only regular files (`extractfile(m)`) and create directories explicitly (safe identically across Python 3.10–3.14).
- `download_model`: enforce `spec.url.startswith("https://")`, stream 64 KB chunks updating `hashlib.sha256()`, check `cancel.is_set()` before/during reads, verify digest, extract into sibling temp dir, locate directory containing all 4 required files, swap into `model_path(lang)` cleanly (using backup-and-replace if updating an existing install), and remove temp files/dirs in `finally`.

- [ ] **Step 4: Run tests, lint, and Qt-free check**

Run: `ruff check . && PYTHONPATH="src" pytest tests/test_speech_models.py -v && PYTHONPATH="src" python3 -c "import sys, mirada.speech_models; assert not any(m.startswith('PySide6') for m in sys.modules)"`
Expected: 0 ruff errors, all `test_speech_models.py` tests PASS, Qt-free check exits 0.

- [ ] **Step 5: Commit**

```bash
git add src/mirada/speech_models.py tests/test_speech_models.py
git commit -m "feat(speech): add Qt-free speech model catalog and SHA-256 verified downloader"
```

---

### Task 4: Lock-Free Audio Sink in `VoiceMeter` & Qt-Free `WordTracker` Worker

**Files:**
- Modify: `src/mirada/audio.py:70-136`
- Create: `src/mirada/speech.py`
- Modify: `tests/test_audio.py`
- Create: `tests/test_speech.py`

**Interfaces:**
- Consumes: `mirada.aligner` (`ScriptAligner`, `tokenize_script`), `mirada.speech_models` (`MODELS`, `ModelSpec`, `is_model_installed`, `model_path`), optional `sherpa_onnx`
- Produces:
  - `VoiceMeter.samplerate: int`, `VoiceMeter.set_audio_sink(sink: Callable[[object, int], None] | None) -> None`
  - `mirada.speech`: `SPEECH_OK: bool`, `SPEECH_ERR: str`, `class WordTracker` with `.active`, `.error`, `.error_code` (`""` | `"no_engine"` | `"no_model"` | `"load_error"`), `.lang`, `.word_index`, `.last_heard`, `.start(script_text, lang, *, recognizer_factory=None) -> bool`, `.push_audio(samples, samplerate) -> None`, `.seek(word_index) -> None`, `.set_paused(paused) -> None`, `.stop() -> None`, `.shutdown() -> None`

- [ ] **Step 1: Write failing tests in `tests/test_audio.py` and `tests/test_speech.py`**

In `tests/test_audio.py`:
- `test_audio_sink_forwards_copy_and_is_thread_safe`: verify `_cb` calls sink with a contiguous 1D copy and `v.samplerate`, modifying input buffer afterward doesn't mutate the delivered copy, and concurrently toggling `set_audio_sink(fn)` / `set_audio_sink(None)` never raises.

In `tests/test_speech.py` (using a lightweight fake `OnlineRecognizer` + `OnlineStream` injected via `recognizer_factory` so tests run fast and deterministically with or without `sherpa-onnx` installed):
- `test_word_tracker_missing_engine_or_model_fails_honestly`: when `SPEECH_OK` is `False`, `start()` returns `False` with `active is False` and `error_code == "no_engine"`; when `SPEECH_OK` is `True` and `is_model_installed` is `False`, `start()` returns `False` with `error_code == "no_model"`.
- `test_word_tracker_streams_audio_and_caches_recognizer`: feeds audio chunks with sample rate `48000`, verifies `accept_waveform(48000, ...)` is called on worker thread, `word_index` advances as partial/endpoint text matches script, and stopping + restarting with the same `lang` reuses the cached recognizer (factory invoked once), while switching `lang` reloads it.
- `test_word_tracker_drops_when_queue_full_never_blocks`: pushing 200 chunks without a running worker completes instantaneously without raising or exceeding `maxsize=64`.
- `test_word_tracker_pause_drains_and_seek_resets_without_stale_advance` *(Review Focus #4)*: while paused, pushed audio chunks are drained without invoking `accept_waveform`/`decode_stream`, and resuming resets the stream first; calling `seek(5)` sets a reset processed strictly on the worker thread so subsequent speech advances from index `5` and pre-seek utterance text cannot override it.

- [ ] **Step 2: Run tests to verify they fail**

Run: `PYTHONPATH="src:$HOME/.local/share/mirada/venv/lib/python3.14/site-packages" pytest tests/test_audio.py tests/test_speech.py -v`
Expected: FAIL (`set_audio_sink` missing / `mirada.speech` missing).

- [ ] **Step 3: Update `src/mirada/audio.py` and implement `src/mirada/speech.py`**

In `src/mirada/audio.py`:
- Add `self.samplerate: int = 16000` and `self._audio_sink = None` in `VoiceMeter.__init__`.
- Add `set_audio_sink(self, sink) -> None` assigning `self._audio_sink = sink`.
- In `start()`, after creating `self.stream`, set `self.samplerate = int(round(getattr(self.stream, "samplerate", 16000) or 16000))`.
- In `_cb()`, snapshot `sink = self._audio_sink`; if `sink is not None`: call `sink(indata[:, 0].copy(), self.samplerate)` (guarding against exceptions so PortAudio callback never crashes).

In `src/mirada/speech.py`:
- Optional `import sherpa_onnx` setting `SPEECH_OK` / `SPEECH_ERR`.
- Default recognizer builder `_build_recognizer(spec: ModelSpec, path: Path)` calls `sherpa_onnx.OnlineRecognizer.from_transducer(tokens=str(path / spec.tokens), encoder=str(path / spec.encoder), decoder=str(path / spec.decoder), joiner=str(path / spec.joiner), num_threads=2, sample_rate=16000, feature_dim=80, model_type=spec.model_type, enable_endpoint_detection=True, rule1_min_trailing_silence=2.4, rule2_min_trailing_silence=1.2, rule3_min_utterance_length=20.0, decoding_method="greedy_search", provider="cpu")`.
- `WordTracker`: bounded `queue.Queue(maxsize=64)`, `_state_lock = threading.Lock()`, `_stop = threading.Event()`, `_paused = threading.Event()`, `_reset_pending = threading.Event()`, cached `(lang, model_dir, recognizer)`. Worker thread exclusively touches `OnlineStream` (`accept_waveform`, `is_ready`, `decode_stream`, `get_result`, `is_endpoint`, `reset`). `stop()` sets `_stop`, pushes sentinel `None`, and joins worker cleanly (`timeout=2.0`); `shutdown()` calls `stop()` and clears cached recognizer.

- [ ] **Step 4: Run tests, lint, and Qt-free check**

Run: `ruff check . && PYTHONPATH="src:$HOME/.local/share/mirada/venv/lib/python3.14/site-packages" pytest tests/test_audio.py tests/test_speech.py -v && PYTHONPATH="src" python3 -c "import sys, mirada.audio, mirada.speech; assert not any(m.startswith('PySide6') for m in sys.modules)"`
Expected: 0 ruff errors, all `test_audio.py` and `test_speech.py` tests PASS, Qt-free check exits 0.

- [ ] **Step 5: Commit**

```bash
git add src/mirada/audio.py src/mirada/speech.py tests/test_audio.py tests/test_speech.py
git commit -m "feat(speech): add lock-free audio sink and Qt-free streaming WordTracker"
```

---

### Task 5: `Prompter` Word-to-Y Mapping, Smooth Easing & Manual Seek Sync

**Files:**
- Modify: `src/mirada/prompter.py`
- Modify: `src/mirada/i18n.py` (add `"prompter.status_words"`)
- Modify: `tests/test_gui_smoke.py`

**Interfaces:**
- Consumes: `mirada.aligner.tokenize_script`, `mirada.speech.WordTracker`
- Produces:
  - `Prompter.__init__(self, conf: dict, text: str, voice: VoiceMeter, tracker: WordTracker | None = None)`
  - `Prompter.voice_toggled = Signal()`
  - `Prompter.words: list[ScriptWord]`, `Prompter.word_y: list[float]`
  - `Prompter.using_word_tracking(self) -> bool`
  - `Prompter.target_offset_for_word(self, word_index: int) -> float`
  - `Prompter.word_index_for_offset(self, offset: float) -> int`

- [ ] **Step 1: Write failing offscreen GUI tests in `tests/test_gui_smoke.py`**

Include tests covering:
- `test_prompter_word_tracking_eases_to_word_and_syncs_manual_seek`: create `Prompter` with a fake active tracker + active `voice.stream`, `voice=True`, `voice_mode="words"`, `countdown=0`:
  1. When `tracker.word_index == -1` (no match yet), `tick()` keeps `offset == 0.0` (does NOT scroll on silence or fixed speed) and drops timer to `FPS_VOICE`.
  2. Advancing `tracker.word_index` to a word near the bottom causes `tick()` to ease `offset` smoothly toward `target_offset_for_word(idx)` with timer at `FPS_MOVING`, settling at `target_offset` and dropping back to `FPS_VOICE`.
  3. Manual `jump_section(0)`, `restart()`, `wheelEvent()`, and `handle_remote("back"|"fwd")` sync `self._target_offset = self.offset` and call `tracker.seek(...)`.
  4. Pausing (`Space`) or hovering (`hover_pause=True`) calls `tracker.set_paused(True)` and stops easing.
  5. `p.grab()` paints cleanly without error.
- `test_prompter_word_tracking_handles_empty_and_heading_only_scripts` *(Review Focus #2)*: `Prompter` constructed with `""` and `"# Only heading\n\n# Two"` with an active tracker builds `words == []`, `word_y == []`, `tick()` / `restart()` / `jump_section(0)` / `wheelEvent()` / `grab()` succeed with zero exceptions.

- [ ] **Step 2: Run tests to verify they fail**

Run: `PYTHONPATH="src:$HOME/.local/share/mirada/venv/lib/python3.14/site-packages" QT_QPA_PLATFORM=offscreen pytest tests/test_gui_smoke.py -k "word_tracking" -v`
Expected: FAIL (`Prompter.__init__` unexpected keyword `tracker`).

- [ ] **Step 3: Implement word-following in `src/mirada/prompter.py` and add `"prompter.status_words"` to `src/mirada/i18n.py`**

In `src/mirada/i18n.py`:
- Add `"prompter.status_words": ("palabras", "words")`.

In `src/mirada/prompter.py`:
- Add `voice_toggled = Signal()`, accept `tracker: WordTracker | None = None`, initialize `self.tracker = tracker`, `self._target_offset = 0.0`, `self._last_word_idx = -1`.
- In `build_doc()`: compute `self.words = tokenize_script(self.text)`.
- In `relayout()`: while walking `doc` blocks (`bi = 0, 1, ...`), build `block_map[bi] = (block, lay.blockBoundingRect(block).top())`, then compute `self.word_y` for every `w` in `self.words` via `line = block.layout().lineForTextPosition(w.char_start)` (`top + line.y()` if valid else `top`), and refresh `self._target_offset` if `using_word_tracking()` and `self._last_word_idx >= 0`.
- Implement `reading_anchor() -> float` (`self.text_rect().height() * 0.22`), `using_word_tracking() -> bool`, `target_offset_for_word(idx)`, and `word_index_for_offset(offset)` (binary search / scan over `self.word_y` returning `first_idx - 1` right before the line at `offset + reading_anchor()`).
- In `tick()`:
  - Compute `effective_paused = self.paused or now < self.countdown_end or (self.hovering and self.conf["hover_pause"]) or not self.conf["voice"]`.
  - If `self.tracker is not None and self.tracker.active`: call `self.tracker.set_paused(effective_paused)`.
  - If `self.using_word_tracking()`:
    - When not `effective_paused`: read `widx = self.tracker.word_index`; if `widx != self._last_word_idx and widx >= 0`: update `self._last_word_idx = widx` and `self._target_offset = self.target_offset_for_word(widx)`.
    - Ease `self.offset` toward `self._target_offset` (`diff = self._target_offset - self.offset`; snap if `abs(diff) <= 0.5` else add `diff * min(1.0, 1.0 - math.exp(-8.0 * dt))`) only when not `effective_paused`.
    - Set timer interval to `FPS_MOVING` while easing (`abs(self._target_offset - self.offset) > 0.5`) or during countdown, else `FPS_VOICE`.
  - Otherwise keep existing fixed-speed / volume-gate branch untouched.
- Sync manual jumps/scrolls (`restart`, `jump_section`, `wheelEvent`, `handle_remote("fwd"|"back")`) via a helper `_sync_manual_offset(seek_index: int | None = None)` updating `self._target_offset = self.offset`, `self._last_word_idx`, and calling `self.tracker.seek(...)` when `self.tracker is not None and self.tracker.active`.
- In `keyPressEvent(Key_V)`: toggle `self.conf["voice"]`, emit `self.voice_toggled.emit()`, and only call `self.voice.start(...)` directly when `self.tracker is None` (standalone prompter without `MainWindow`).
- In `paintEvent()`: when `self.using_word_tracking()`, set `status = self._t("prompter.status_words")` (and still append `prompter.status_hover` when hovering) instead of `px/s · voice`.

- [ ] **Step 4: Run tests and lint**

Run: `ruff check . && PYTHONPATH="src:$HOME/.local/share/mirada/venv/lib/python3.14/site-packages" QT_QPA_PLATFORM=offscreen pytest tests/test_config.py tests/test_gui_smoke.py -v`
Expected: 0 ruff errors; all tests PASS.

- [ ] **Step 5: Commit**

```bash
git add src/mirada/prompter.py src/mirada/i18n.py tests/test_gui_smoke.py
git commit -m "feat(prompter): map script words to Y coordinates with smooth word-following"
```

---

### Task 6: `SettingsDialog` Model Manager & `MainWindow` Live Word-Tracking + Fallback

**Files:**
- Modify: `src/mirada/i18n.py`
- Modify: `src/mirada/settings.py`
- Modify: `src/mirada/app.py`
- Modify: `tests/test_gui_smoke.py`

**Interfaces:**
- Consumes: `mirada.config` (`VOICE_MODES`, `SPEECH_LANGS`), `mirada.speech` (`SPEECH_OK`, `WordTracker`), `mirada.speech_models` (`MODELS`, `DownloadCancelled`, `delete_model`, `download_model`, `is_model_installed`, `resolve_speech_lang`), `mirada.prompter.Prompter`
- Produces:
  - `SettingsDialog`: `voice_mode`, `speech_lang`, `model_status`, `model_btn`, async download with `_dl_progress`/`_dl_done` signals & cancel on close
  - `MainWindow`: `self.word_tracker`, `_configure_audio_tracking(script_text)` with honest fallback + live settings & `Key_V` handling

- [ ] **Step 1: Write failing offscreen GUI tests in `tests/test_gui_smoke.py`**

Include tests covering:
- `test_words_mode_missing_model_falls_back_honestly_and_live_switches` *(Review Focus #5)*:
  1. Start prompter with `voice=True`, `voice_mode="words"`, `speech_lang="en"` when `word_tracker.start()` returns `False` (missing engine/model): `voice.start()` still runs, audio sink stays `None`, `prompter.using_word_tracking()` is `False`, and `w.status.currentMessage()` shows localized fallback text.
  2. When `word_tracker.start()` succeeds, audio sink is attached to `w.voice`, `prompter.using_word_tracking()` is `True`.
  3. Opening Settings live while prompter is open and switching `words -> volume` stops `word_tracker` and detaches sink; switching `volume -> words` starts `word_tracker`, attaches sink, and calls `word_tracker.seek(prompter.word_index_for_offset(prompter.offset))`; closing prompter stops tracker and clears sink; closing `MainWindow` calls `word_tracker.shutdown()`.
- `test_settings_dialog_voice_mode_and_cancels_download_on_close` *(Review Focus #5)*:
  1. Selecting `voice_mode="words"` disables volume sensitivity slider & calibrate button; selecting `"volume"` re-enables them.
  2. Applying `voice_mode="words"` and `speech_lang="en"` writes both keys to `conf`.
  3. Clicking `model_btn` starts download thread, emits progress updating button/status, and closing/rejecting the dialog mid-download sets the `cancel` event without raising `RuntimeError` on destroyed widgets; when model is already installed, clicking `model_btn` deletes it and refreshes status.

- [ ] **Step 2: Run tests to verify they fail**

Run: `PYTHONPATH="src:$HOME/.local/share/mirada/venv/lib/python3.14/site-packages" QT_QPA_PLATFORM=offscreen pytest tests/test_gui_smoke.py -k "words_mode or cancels_download" -v`
Expected: FAIL (`SettingsDialog` missing `voice_mode` / `MainWindow` missing `word_tracker`).

- [ ] **Step 3: Add bilingual i18n keys in `src/mirada/i18n.py` and wire `src/mirada/settings.py` + `src/mirada/app.py`**

In `src/mirada/i18n.py`:
- Add `(es, en)` pairs with identical `{placeholders}` for:
  - `settings.voice_mode`, `settings.voice_mode_volume`, `settings.voice_mode_words`
  - `settings.speech_lang`, `settings.speech_lang_auto`
  - `settings.model`, `settings.model_no_engine`, `settings.model_ready`, `settings.model_missing`, `settings.model_download`, `settings.model_cancel`, `settings.model_delete`, `settings.model_downloading`, `settings.model_cancelled`, `settings.model_error`
  - `status.words_fallback` (with `{err}` placeholder)

In `src/mirada/settings.py`:
- Add `self.voice_mode` (`"volume"`, `"words"`), `self.speech_lang` (`"auto"`, `"es"`, `"en"`), `self.model_status` (`QLabel`), and `self.model_btn` (`QPushButton`).
- Add Qt signals `_dl_progress = Signal(int, int)` and `_dl_done = Signal(bool, str)` connected to `_on_dl_progress` / `_on_dl_done` so worker thread never touches Qt widgets directly.
- `_update_voice_controls()` refreshes enabled state of `sens`/`calib_btn` (enabled only when `voice` checked and `voice_mode == "volume"` and `AUDIO_OK`) and updates model status/button for `resolve_speech_lang(self.speech_lang.currentData(), self.language.currentData())`.
- `_toggle_model_action()`: cancels active download, deletes installed model, or starts daemon download thread calling `download_model(...)`.
- In `done(r)`: set `self._dl_cancel.set()` if downloading and disconnect `_dl_progress`/`_dl_done` cleanly before `super().done(r)`.
- In `apply()`: save `c["voice_mode"]` and `c["speech_lang"]`.

In `src/mirada/app.py`:
- Instantiate `self.word_tracker = WordTracker()` in `MainWindow.__init__`.
- Add `_configure_audio_tracking(self, script_text: str, *, prev_device: str | None = None, seek_word: int | None = None) -> None` handling all transitions (`voice=False`, `voice_mode="volume"`, `voice_mode="words"` with localized `status.words_fallback` mapped from `word_tracker.error_code`/`error`, plus optional `seek_word`). Preserve existing live-mic invariant: when `voice` is `True`, `self.voice.stream is not None`, and `prev_device == self.conf["input_device"]`, do NOT restart `self.voice` (keeps `test_open_settings_updates_live_voice` green).
- Use `_configure_audio_tracking()` from `start_prompter()`, `open_settings()`, and `_on_prompter_voice_toggled()` (connected to `self.prompter.voice_toggled`).
- Pass `tracker=self.word_tracker` to `Prompter(...)`.
- In `on_prompter_closed()`: detach `self.voice.set_audio_sink(None)`, call `self.word_tracker.stop()`, `self.voice.stop()`, `save_conf(self.conf)`.
- In `closeEvent()`: call `self.word_tracker.shutdown()`.

- [ ] **Step 4: Run full test suite and lint**

Run: `ruff check . && PYTHONPATH="src:$HOME/.local/share/mirada/venv/lib/python3.14/site-packages" QT_QPA_PLATFORM=offscreen pytest -v`
Expected: 0 ruff errors; all tests across all suites PASS.

- [ ] **Step 5: Commit**

```bash
git add src/mirada/i18n.py src/mirada/settings.py src/mirada/app.py tests/test_gui_smoke.py
git commit -m "feat(ui): wire word-tracking settings, model downloads, and live fallback"
```

---

### Task 7: Installer `--speech` Option, Docs Sync & Full Milestone Verification

**Files:**
- Modify: `install.sh`
- Modify: `README.md`, `README.en.md`, `CONTRIBUTING.md`, `CHANGELOG.md`, `SPEC.md`, `PROGRESS.md`

**Interfaces:**
- Consumes: All modules and tests from Tasks 1–6.
- Produces: Optional `bash install.sh --speech`, updated Spanish/English docs, completed `SPEECH-01` checklist in `SPEC.md` and `PROGRESS.md`.

- [ ] **Step 1: Add `--speech` flag to `install.sh`**

Accept optional `--speech` argument (exiting 2 with usage on unknown args): when passed, install `"$SRC[speech]"` instead of `"$SRC"`, and print a short hint about enabling Word Tracking in Settings.

- [ ] **Step 2: Update documentation (`README.md`, `README.en.md`, `CONTRIBUTING.md`, `CHANGELOG.md`)**

- `README.md` & `README.en.md`: document optional offline word-tracking (`pip install 'mirada[speech]'` or `bash install.sh --speech`), on-demand EN/ES models stored in `~/.local/share/mirada/models/`, and update the Limitations bullet to describe both Volume mode (default) and Word-tracking mode.
- `CONTRIBUTING.md`: add `aligner.py`, `speech_models.py`, and `speech.py` to the module table.
- `CHANGELOG.md`: add a `## Sin publicar` entry describing offline word-tracking (`sherpa-onnx`, EN/ES models, model manager in Settings).

- [ ] **Step 3: Update `SPEC.md` and `PROGRESS.md`**

Mark `SPEECH-01` as `COMPLETED` with all checkboxes checked, updated test counts, and exact verification commands recorded.

- [ ] **Step 4: Run full milestone verification gates**

Run all checks (including both with PySide6 and Qt-free pure-Python checks):
```bash
ruff check .
PYTHONPATH="src:$HOME/.local/share/mirada/venv/lib/python3.14/site-packages" QT_QPA_PLATFORM=offscreen pytest -v
PYTHONPATH="src" pytest -v
PYTHONPATH="src" python3 -c "import sys, mirada.config, mirada.audio, mirada.geometry, mirada.i18n, mirada.aligner, mirada.speech_models, mirada.speech; assert not any(m.startswith('PySide6') for m in sys.modules)"
desktop-file-validate data/mirada.desktop
appstreamcli validate --no-net data/io.github.jleiva831.mirada.metainfo.xml
bash -n install.sh
```
Expected:
- `ruff check .`: 0 errors.
- Offscreen `pytest -v`: 0 failures (all 58 baseline + all new `SPEECH-01` tests passing).
- Pure-Python `pytest -v` (without PySide6): 0 failures (GUI/remote suites skipped cleanly).
- Qt-free import check: exits 0.
- `desktop-file-validate` & `appstreamcli validate --no-net`: 0 errors.
- `bash -n install.sh`: exits 0 (plus `shellcheck install.sh` if installed).

- [ ] **Step 5: Commit**

```bash
git add install.sh README.md README.en.md CONTRIBUTING.md CHANGELOG.md SPEC.md PROGRESS.md
git commit -m "docs(speech): add --speech installer option and complete SPEECH-01 docs"
```
