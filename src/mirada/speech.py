"""Seguimiento de palabras en streaming con sherpa-onnx, sin dependencias de Qt."""
from __future__ import annotations

import queue
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .aligner import ScriptAligner, tokenize_script
from .speech_models import MODELS, ModelSpec, is_model_installed, model_path

try:
    import sherpa_onnx
    SPEECH_OK = True
    SPEECH_ERR = ""
except Exception as e:
    sherpa_onnx = None
    SPEECH_OK = False
    SPEECH_ERR = str(e)

_QUEUE_MAXSIZE = 64
_RESET_MARKER = object()


def _build_recognizer(spec: ModelSpec, path: Path) -> Any:
    """Construye el reconocedor en streaming de sherpa-onnx en CPU."""
    return sherpa_onnx.OnlineRecognizer.from_transducer(
        tokens=str(path / spec.tokens),
        encoder=str(path / spec.encoder),
        decoder=str(path / spec.decoder),
        joiner=str(path / spec.joiner),
        num_threads=2,
        sample_rate=16000,
        feature_dim=80,
        model_type=spec.model_type,
        enable_endpoint_detection=True,
        rule1_min_trailing_silence=2.4,
        rule2_min_trailing_silence=1.2,
        rule3_min_utterance_length=20.0,
        decoding_method="greedy_search",
        provider="cpu",
    )


class WordTracker:
    """Ejecuta reconocimiento ASR en segundo plano y alinea palabras con el guion."""

    def __init__(self) -> None:
        self.active: bool = False
        self.error: str = ""
        self.error_code: str = ""
        self.lang: str = ""
        self.word_index: int = -1

        self._queue: queue.Queue[tuple[Any, int, int] | object | None] = queue.Queue(maxsize=_QUEUE_MAXSIZE)
        self._state_lock = threading.Lock()
        self._stop = threading.Event()
        self._paused = threading.Event()
        self._reset_pending = threading.Event()
        self._seek_seq = 0
        self._aligner: ScriptAligner | None = None
        self._thread: threading.Thread | None = None
        self._cached_key: tuple[str, Path] | None = None
        self._recognizer: Any = None

    def _drain_queue(self) -> None:
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break

    def start(
        self,
        script_text: str,
        lang: str,
        *,
        recognizer_factory: Callable[[ModelSpec, Path], Any] | None = None,
    ) -> bool:
        """Inicia el hilo de seguimiento para `script_text` en el idioma `lang`."""
        self.stop()
        self.error = ""
        self.error_code = ""
        self.lang = ""
        with self._state_lock:
            self._aligner = None
            self.word_index = -1

        spec = MODELS.get(lang)
        if spec is None:
            self.error_code = "no_model"
            self.error = f"Unsupported speech language: {lang!r}"
            return False

        if recognizer_factory is None:
            if not SPEECH_OK:
                self.error_code = "no_engine"
                self.error = SPEECH_ERR or "sherpa-onnx not available"
                return False
            if not is_model_installed(lang):
                self.error_code = "no_model"
                self.error = f"Speech model not installed: {lang}"
                return False

        target_dir = model_path(lang)
        cache_key = (lang, target_dir)
        if self._cached_key != cache_key or self._recognizer is None:
            self._recognizer = None
            self._cached_key = None
            builder = recognizer_factory or _build_recognizer
            try:
                self._recognizer = builder(spec, target_dir)
                self._cached_key = cache_key
            except Exception as e:
                self._recognizer = None
                self._cached_key = None
                self.active = False
                self.lang = ""
                self.error_code = "load_error"
                self.error = str(e)
                return False

        aligner = ScriptAligner(tokenize_script(script_text))
        with self._state_lock:
            self._aligner = aligner
            self.word_index = -1
            self._seek_seq += 1

        self._drain_queue()
        self._stop.clear()
        self._paused.clear()
        self._reset_pending.clear()
        self.lang = lang
        self.active = True
        self._thread = threading.Thread(
            target=self._worker,
            args=(self._recognizer, aligner),
            daemon=True,
            name="mirada-speech",
        )
        self._thread.start()
        return True

    def push_audio(self, samples: Any, samplerate: int) -> None:
        """Encola audio de forma no bloqueante; descarta si la cola está llena o en pausa."""
        seq = self._seek_seq
        if not self.active or self._paused.is_set() or self._stop.is_set():
            return
        try:
            self._queue.put_nowait((samples, int(samplerate), seq))
        except queue.Full:
            pass

    def seek(self, word_index: int) -> None:
        """Salta manualmente a `word_index` y solicita reinicio del stream en el hilo trabajador."""
        with self._state_lock:
            if self._aligner is not None:
                self._aligner.seek(word_index)
                self.word_index = self._aligner.cursor
            else:
                self.word_index = max(-1, int(word_index))
            self._seek_seq += 1
            self._reset_pending.set()
            if not self._stop.is_set():
                self._drain_queue()
                try:
                    self._queue.put_nowait(_RESET_MARKER)
                except queue.Full:
                    pass

    def set_paused(self, paused: bool) -> None:
        """Pausa o reanuda la decodificación; al pausar vacía la cola y marca reinicio de stream."""
        if paused:
            if not self._paused.is_set():
                with self._state_lock:
                    if not self._paused.is_set():
                        self._paused.set()
                        if self._aligner is not None:
                            self._aligner.reset_utterance()
                        self._seek_seq += 1
                        self._reset_pending.set()
                self._drain_queue()
        elif self._paused.is_set():
            self._paused.clear()

    def stop(self) -> None:
        """Detiene el hilo trabajador conservando en caché el reconocedor cargado."""
        self.active = False
        self._stop.set()
        self._drain_queue()
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            pass
        thread = self._thread
        self._thread = None
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=2.0)

    def shutdown(self) -> None:
        """Detiene el seguimiento y libera el reconocedor cacheado."""
        self.stop()
        self._recognizer = None
        self._cached_key = None
        with self._state_lock:
            self._aligner = None

    def _consume_reset(self) -> tuple[bool, int]:
        with self._state_lock:
            need_reset = self._reset_pending.is_set()
            if need_reset:
                self._reset_pending.clear()
            return need_reset, self._seek_seq

    def _worker(self, recognizer: Any, aligner: ScriptAligner) -> None:
        try:
            stream = recognizer.create_stream()
        except Exception as e:
            with self._state_lock:
                if self._recognizer is recognizer:
                    self._recognizer = None
                    self._cached_key = None
                self.error_code = "load_error"
                self.error = str(e)
                self.active = False
            return

        prev_text = ""
        try:
            while not self._stop.is_set():
                if self._paused.is_set():
                    self._reset_pending.set()
                    prev_text = ""
                    if not self._stop.is_set():
                        self._drain_queue()
                elif self._reset_pending.is_set():
                    should_reset, _ = self._consume_reset()
                    if should_reset:
                        recognizer.reset(stream)
                        prev_text = ""
                        continue

                try:
                    item = self._queue.get(timeout=0.05)
                except queue.Empty:
                    continue

                if item is None or self._stop.is_set():
                    break
                if self._paused.is_set():
                    self._reset_pending.set()
                    prev_text = ""
                    if not self._stop.is_set():
                        self._drain_queue()
                    continue
                if item is _RESET_MARKER:
                    continue

                need_reset, seq = self._consume_reset()
                if need_reset:
                    recognizer.reset(stream)
                    prev_text = ""

                samples, samplerate, chunk_seq = item
                if chunk_seq != seq:
                    continue
                stream.accept_waveform(samplerate, samples)
                while recognizer.is_ready(stream):
                    if self._stop.is_set():
                        break
                    recognizer.decode_stream(stream)

                if self._stop.is_set():
                    break

                raw_result = recognizer.get_result(stream)
                text = raw_result if isinstance(raw_result, str) else getattr(raw_result, "text", "")
                endpoint = bool(recognizer.is_endpoint(stream))
                if endpoint:
                    recognizer.reset(stream)

                if not endpoint and text == prev_text:
                    continue

                with self._state_lock:
                    if (
                        seq != self._seek_seq
                        or self._reset_pending.is_set()
                        or self._stop.is_set()
                        or self._paused.is_set()
                    ):
                        prev_text = ""
                        continue
                    new_idx = aligner.commit_endpoint(text) if endpoint else aligner.feed_partial(text)
                    prev_text = "" if endpoint else text
                    if new_idx is not None:
                        self.word_index = new_idx
        except Exception as e:
            with self._state_lock:
                self.error_code = "load_error"
                self.error = str(e)
                self.active = False
