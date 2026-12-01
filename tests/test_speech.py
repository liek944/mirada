from __future__ import annotations

import threading
import time
from collections import deque
from pathlib import Path

from mirada import speech
from mirada.speech import WordTracker
from mirada.speech_models import ModelSpec


def _wait_until(predicate, timeout: float = 2.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.005)
    raise AssertionError("Timed out waiting for condition")


class _FakeStream:
    def __init__(self, events: list[tuple[str, int]]) -> None:
        self.events = events
        self.chunks: list[tuple[int, object]] = []
        self.pending: deque[tuple[str, bool]] = deque()
        self.current_text: str = ""
        self.endpoint: bool = False
        self.thread_ids: set[int] = set()
        self.decode_calls = 0

    def accept_waveform(self, samplerate: int, samples: object) -> None:
        tid = threading.get_ident()
        self.thread_ids.add(tid)
        self.events.append(("accept_waveform", tid))
        self.chunks.append((samplerate, samples))
        if isinstance(samples, tuple) and len(samples) == 2 and isinstance(samples[0], str):
            text, is_end = samples
            self.pending.append((text, bool(is_end)))
        elif isinstance(samples, dict):
            self.pending.append((str(samples.get("text", "")), bool(samples.get("endpoint", False))))


class _FakeRecognizer:
    def __init__(self, spec: ModelSpec, path: Path) -> None:
        self.spec = spec
        self.path = path
        self.streams: list[_FakeStream] = []
        self.events: list[tuple[str, int]] = []
        self.main_thread_id = threading.get_ident()
        self.decode_gate: threading.Event | None = None
        self.block_on_text: str | None = None
        self.in_decode = threading.Event()

    def create_stream(self) -> _FakeStream:
        self.events.append(("create_stream", threading.get_ident()))
        stream = _FakeStream(self.events)
        self.streams.append(stream)
        return stream

    def is_ready(self, stream: _FakeStream) -> bool:
        self.events.append(("is_ready", threading.get_ident()))
        return bool(stream.pending)

    def decode_stream(self, stream: _FakeStream) -> None:
        tid = threading.get_ident()
        self.events.append(("decode_stream", tid))
        stream.decode_calls += 1
        text, is_end = stream.pending.popleft()
        if self.block_on_text is not None and text == self.block_on_text and self.decode_gate is not None:
            self.in_decode.set()
            self.decode_gate.wait(timeout=2.0)
        stream.current_text = text
        stream.endpoint = is_end

    def get_result(self, stream: _FakeStream) -> str:
        self.events.append(("get_result", threading.get_ident()))
        return stream.current_text

    def is_endpoint(self, stream: _FakeStream) -> bool:
        self.events.append(("is_endpoint", threading.get_ident()))
        return stream.endpoint

    def reset(self, stream: _FakeStream) -> None:
        self.events.append(("reset", threading.get_ident()))
        stream.pending.clear()
        stream.current_text = ""
        stream.endpoint = False


def test_word_tracker_missing_engine_or_model_fails_honestly(monkeypatch):
    wt = WordTracker()

    monkeypatch.setattr(speech, "SPEECH_OK", False)
    monkeypatch.setattr(speech, "SPEECH_ERR", "No sherpa-onnx installed")
    assert wt.start("hello world", "en") is False
    assert wt.active is False
    assert wt.error_code == "no_engine"
    assert "sherpa-onnx" in wt.error

    monkeypatch.setattr(speech, "SPEECH_OK", True)
    monkeypatch.setattr(speech, "SPEECH_ERR", "")
    monkeypatch.setattr(speech, "is_model_installed", lambda _lang: False)
    assert wt.start("hello world", "en") is False
    assert wt.active is False
    assert wt.error_code == "no_model"

    assert wt.start("bonjour", "fr") is False
    assert wt.active is False
    assert wt.error_code == "no_model"

    def broken_factory(_spec: ModelSpec, _path: Path) -> object:
        raise RuntimeError("corrupt onnx weights")

    assert wt.start("hello world", "en", recognizer_factory=broken_factory) is False
    assert wt.active is False
    assert wt.error_code == "load_error"
    assert "corrupt onnx weights" in wt.error


def test_word_tracker_streams_audio_and_caches_recognizer(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    created: list[_FakeRecognizer] = []

    def factory(spec: ModelSpec, path: Path) -> _FakeRecognizer:
        rec = _FakeRecognizer(spec, path)
        created.append(rec)
        return rec

    wt = WordTracker()
    script = "alpha bravo charlie delta echo foxtrot"
    main_tid = threading.get_ident()

    assert wt.start(script, "en", recognizer_factory=factory) is True
    assert wt.active is True
    assert wt.error_code == ""
    assert wt.error == ""
    assert wt.lang == "en"
    assert wt.word_index == -1
    assert len(created) == 1

    rec_en = created[0]
    wt.push_audio(("alpha bravo", False), 48000)
    _wait_until(lambda: wt.word_index == 1)

    wt.push_audio(("alpha bravo charlie delta", True), 48000)
    _wait_until(lambda: wt.word_index == 3)

    stream = rec_en.streams[0]
    assert [sr for sr, _ in stream.chunks] == [48000, 48000]
    assert main_tid not in stream.thread_ids
    assert all(tid != main_tid for _ev, tid in rec_en.events)
    assert any(ev == "reset" for ev, _tid in rec_en.events)

    wt.stop()
    assert wt.active is False

    # Reutiliza el reconocedor cacheado para el mismo idioma y ruta
    assert wt.start(script, "en", recognizer_factory=factory) is True
    assert len(created) == 1
    wt.stop()

    # Cambia de idioma -> recarga reconocedor
    assert wt.start("uno dos tres cuatro", "es", recognizer_factory=factory) is True
    assert len(created) == 2
    assert created[1].spec.lang == "es"

    # shutdown() detiene y limpia la caché
    wt.shutdown()
    assert wt.active is False
    assert wt.start("uno dos tres cuatro", "es", recognizer_factory=factory) is True
    assert len(created) == 3
    wt.shutdown()


def test_word_tracker_drops_when_queue_full_never_blocks():
    wt = WordTracker()
    # Sin worker activo: inactivo y pausado no encolan
    wt.push_audio(b"ignored", 16000)
    assert wt._queue.qsize() == 0

    wt.active = True
    t0 = time.monotonic()
    for i in range(200):
        wt.push_audio((f"chunk-{i}", False), 16000)
    elapsed = time.monotonic() - t0

    assert elapsed < 0.2
    assert wt._queue.qsize() == 64


def test_word_tracker_pause_drains_and_seek_resets_without_stale_advance(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    created: list[_FakeRecognizer] = []

    def factory(spec: ModelSpec, path: Path) -> _FakeRecognizer:
        rec = _FakeRecognizer(spec, path)
        created.append(rec)
        return rec

    wt = WordTracker()
    script = "wzero wone wtwo wthree wfour wfive wsix wseven weight wnine"
    main_tid = threading.get_ident()

    assert wt.start(script, "en", recognizer_factory=factory) is True
    rec = created[0]

    wt.push_audio(("wzero wone", False), 16000)
    _wait_until(lambda: wt.word_index == 1)
    stream = rec.streams[0]

    # Pausar: los audios empujados se descartan sin decodificar y reanudar resetea antes de aceptar audio
    accept_count_before_pause = len(stream.chunks)
    decode_count_before_pause = stream.decode_calls
    wt.set_paused(True)
    for _ in range(5):
        wt.push_audio(("wtwo wthree wfour", False), 16000)
    time.sleep(0.05)
    assert wt._queue.empty()
    assert len(stream.chunks) == accept_count_before_pause
    assert stream.decode_calls == decode_count_before_pause
    assert wt.word_index == 1

    resets_before_resume = sum(1 for ev, _tid in rec.events if ev == "reset")
    events_before_resume = len(rec.events)
    wt.set_paused(False)
    wt.push_audio(("wtwo wthree", False), 16000)
    _wait_until(lambda: wt.word_index == 3)

    events_after_resume = rec.events[events_before_resume:]
    reset_positions = [i for i, (ev, _tid) in enumerate(events_after_resume) if ev == "reset"]
    accept_positions = [i for i, (ev, _tid) in enumerate(events_after_resume) if ev == "accept_waveform"]
    assert sum(1 for ev, _tid in rec.events if ev == "reset") > resets_before_resume
    assert reset_positions and accept_positions and reset_positions[0] < accept_positions[0]

    # Seek durante una decodificación en curso: ni el chunk en vuelo ni la cola previa pueden pisar el seek(5)
    gate = threading.Event()
    rec.decode_gate = gate
    rec.block_on_text = "wsix wseven weight"
    rec.in_decode.clear()

    wt.push_audio(("wsix wseven weight", False), 16000)
    assert rec.in_decode.wait(timeout=2.0)

    # Encolar audio previo adicional y hacer seek(5) desde el hilo principal
    wt.push_audio(("weight wnine", False), 16000)
    resets_before_seek = sum(1 for ev, _tid in rec.events if ev == "reset")
    events_before_seek = len(rec.events)
    wt.seek(5)
    assert wt.word_index == 5
    # El hilo principal nunca debe tocar reset() directamente
    assert all(tid != main_tid for _ev, tid in rec.events)

    # Liberar la decodificación en vuelo (texto previo al seek que habría saltado al índice 8)
    gate.set()
    rec.block_on_text = None

    # El worker debe resetear antes de aceptar audio posterior al seek y avanzar desde el índice 5
    wt.push_audio(("wsix", False), 16000)
    _wait_until(lambda: wt.word_index == 6)
    assert sum(1 for ev, _tid in rec.events if ev == "reset") > resets_before_seek
    events_after_seek = rec.events[events_before_seek:]
    seek_reset_pos = [i for i, (ev, _tid) in enumerate(events_after_seek) if ev == "reset"]
    seek_accept_pos = [i for i, (ev, _tid) in enumerate(events_after_seek) if ev == "accept_waveform"]
    assert seek_reset_pos and seek_accept_pos and seek_reset_pos[0] < seek_accept_pos[0]
    assert all(tid != main_tid for _ev, tid in rec.events)

    wt.shutdown()


def test_word_tracker_pause_clears_utterance_state_for_repeated_words(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))

    def factory(spec: ModelSpec, path: Path) -> _FakeRecognizer:
        return _FakeRecognizer(spec, path)

    wt = WordTracker()
    assert wt.start("Welcome, welcome back", "en", recognizer_factory=factory) is True

    # Habla la primera palabra como parcial sin endpoint
    wt.push_audio(("welcome", False), 16000)
    _wait_until(lambda: wt.word_index == 0)

    # Pausar y reanudar: el stream se reinicia, así que el siguiente "welcome" debe avanzar a índice 1
    wt.set_paused(True)
    wt.set_paused(False)
    wt.push_audio(("welcome", False), 16000)
    _wait_until(lambda: wt.word_index == 1)

    wt.push_audio(("welcome back", True), 16000)
    _wait_until(lambda: wt.word_index == 2)
    wt.shutdown()


def test_word_tracker_create_stream_error_clears_cached_recognizer(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    calls = 0

    class BrokenStreamRecognizer(_FakeRecognizer):
        def create_stream(self) -> _FakeStream:
            raise RuntimeError("stream init failed")

    def factory(spec: ModelSpec, path: Path) -> _FakeRecognizer:
        nonlocal calls
        calls += 1
        if calls == 1:
            return BrokenStreamRecognizer(spec, path)
        return _FakeRecognizer(spec, path)

    wt = WordTracker()
    assert wt.start("hello world", "en", recognizer_factory=factory) is True
    _wait_until(lambda: wt.active is False and wt.error_code == "load_error")
    assert "stream init failed" in wt.error
    assert wt._recognizer is None
    assert wt._cached_key is None

    # Un nuevo start() debe reconstruir el reconocedor en lugar de reusar el roto
    assert wt.start("hello world", "en", recognizer_factory=factory) is True
    assert calls == 2
    wt.shutdown()


def test_build_recognizer_passes_expected_sherpa_args(monkeypatch, tmp_path):
    captured: dict[str, object] = {}

    class FakeOnlineRecognizer:
        @staticmethod
        def from_transducer(**kwargs):
            captured.update(kwargs)
            return "fake-recognizer"

    class FakeSherpa:
        OnlineRecognizer = FakeOnlineRecognizer

    monkeypatch.setattr(speech, "sherpa_onnx", FakeSherpa())
    spec = speech.MODELS["es"]
    out = speech._build_recognizer(spec, tmp_path)
    assert out == "fake-recognizer"
    assert captured == {
        "tokens": str(tmp_path / spec.tokens),
        "encoder": str(tmp_path / spec.encoder),
        "decoder": str(tmp_path / spec.decoder),
        "joiner": str(tmp_path / spec.joiner),
        "num_threads": 2,
        "sample_rate": 16000,
        "feature_dim": 80,
        "model_type": spec.model_type,
        "enable_endpoint_detection": True,
        "rule1_min_trailing_silence": 2.4,
        "rule2_min_trailing_silence": 1.2,
        "rule3_min_utterance_length": 20.0,
        "decoding_method": "greedy_search",
        "provider": "cpu",
    }


def test_word_tracker_skips_unchanged_partials_until_endpoint(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    created: list[_FakeRecognizer] = []

    def factory(spec: ModelSpec, path: Path) -> _FakeRecognizer:
        rec = _FakeRecognizer(spec, path)
        created.append(rec)
        return rec

    wt = WordTracker()
    assert wt.start("alpha alpha bravo charlie", "en", recognizer_factory=factory) is True

    partials: list[str] = []
    endpoints: list[str] = []
    aligner = wt._aligner
    assert aligner is not None
    orig_partial = aligner.feed_partial
    orig_endpoint = aligner.commit_endpoint

    def spy_partial(text: str):
        partials.append(text)
        return orig_partial(text)

    def spy_endpoint(text: str):
        endpoints.append(text)
        return orig_endpoint(text)

    monkeypatch.setattr(aligner, "feed_partial", spy_partial)
    monkeypatch.setattr(aligner, "commit_endpoint", spy_endpoint)

    for _ in range(5):
        wt.push_audio(("offscript chatter", False), 16000)
    wt.push_audio(("offscript chatter alpha", False), 16000)
    _wait_until(lambda: wt.word_index == 0)
    assert partials == ["offscript chatter", "offscript chatter alpha"]

    # Identical partials stay skipped even after decoding all 3 duplicate chunks
    stream = created[0].streams[0]
    for _ in range(3):
        wt.push_audio(("offscript chatter alpha", False), 16000)
    _wait_until(lambda: stream.decode_calls == 9)
    assert partials == ["offscript chatter", "offscript chatter alpha"]

    # Endpoint commits and clears prev_text so the next utterance advances cleanly
    wt.push_audio(("offscript chatter alpha", True), 16000)
    _wait_until(lambda: len(endpoints) == 1)
    assert endpoints == ["offscript chatter alpha"]

    wt.push_audio(("alpha", False), 16000)
    _wait_until(lambda: wt.word_index == 1)
    wt.shutdown()
