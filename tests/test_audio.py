from mirada.audio import HOLD_SECONDS, VoiceMeter, calibrate, rms_to_level, sensitivity_for_threshold, threshold_for


def test_threshold_monotonic_and_clamped():
    assert threshold_for(0) > threshold_for(50) > threshold_for(100)
    assert threshold_for(-5) == threshold_for(0)
    assert threshold_for(500) == threshold_for(100)


def test_rms_to_level():
    assert rms_to_level(0.0) == 0.0
    assert rms_to_level(1.0) == 1.0
    assert 0.0 < rms_to_level(0.01) < 1.0


def test_speaking_hold():
    v = VoiceMeter()
    v.set_sensitivity(50)
    v.feed(0.95, now=10.0)
    assert v.speaking
    v.feed(0.0, now=10.0 + HOLD_SECONDS / 2)
    assert v.speaking               # todavía dentro del margen
    v.feed(0.0, now=10.0 + HOLD_SECONDS + 0.01)
    assert not v.speaking


def test_quiet_never_speaks():
    v = VoiceMeter()
    v.set_sensitivity(50)
    for i in range(20):
        v.feed(0.05, now=100.0 + i * 0.1)
    assert not v.speaking


def test_sensitivity_threshold_roundtrip():
    for s in (0, 25, 55, 100):
        assert sensitivity_for_threshold(threshold_for(s)) == s


def test_calibrate_quiet_room_is_sensitive():
    sens, noise, too_noisy = calibrate([0.02, 0.03, 0.05] * 30)
    assert not too_noisy and noise < 0.1
    assert sens >= 85


def test_calibrate_fan_noise_lowers_sensitivity():
    quiet = calibrate([0.05] * 50)[0]
    fan = calibrate([0.35, 0.38, 0.40] * 30)[0]
    assert fan < quiet
    # el umbral queda sobre el ruido, y la voz normal (~0.7) lo supera
    assert 0.40 < threshold_for(fan) < 0.7


def test_calibrate_ignores_single_click():
    levels = [0.05] * 95 + [0.95] * 2
    assert calibrate(levels)[1] < 0.1


def test_calibrate_too_noisy():
    sens, _, too_noisy = calibrate([0.75] * 40)
    assert too_noisy and sens == 0


def test_capture_collects_levels():
    v = VoiceMeter()
    v.begin_capture()
    for x in (0.1, 0.2, 0.3):
        v.feed(x, now=1.0)
    assert v.end_capture() == [0.1, 0.2, 0.3]
    v.feed(0.4, now=2.0)
    assert v.end_capture() == []


def test_concurrent_feed_and_end_capture():
    import threading

    v = VoiceMeter()
    stop = threading.Event()
    errors: list[Exception] = []

    def feeder():
        try:
            while not stop.is_set():
                v.feed(0.25, now=1.0)
        except Exception as exc:
            errors.append(exc)

    t = threading.Thread(target=feeder)
    t.start()
    try:
        for _ in range(400):
            v.begin_capture()
            out = v.end_capture()
            assert isinstance(out, list)
    finally:
        stop.set()
        t.join(timeout=5)
    assert not errors


def test_audio_sink_forwards_copy_and_is_thread_safe(monkeypatch):
    import threading

    import pytest

    np = pytest.importorskip("numpy")
    from mirada import audio

    events: list[str] = []

    class FakeStream:
        def __init__(self, **kwargs):
            self.samplerate = 48000.0
            self.kwargs = kwargs

        def start(self):
            events.append(f"start:{v.samplerate}")

        def stop(self):
            pass

        def close(self):
            pass

    class FakeSD:
        def InputStream(self, **kwargs):
            return FakeStream(**kwargs)

    monkeypatch.setattr(audio, "AUDIO_OK", True)
    monkeypatch.setattr(audio, "np", np)
    monkeypatch.setattr(audio, "sd", FakeSD())

    v = VoiceMeter()
    assert v.samplerate == 16000
    assert v.start() is True
    assert v.samplerate == 48000
    assert events == ["start:48000"]

    received: list[tuple[object, int]] = []
    v.set_audio_sink(lambda chunk, sr: received.append((chunk, sr)))

    buf_2d = np.linspace(-0.5, 0.5, 64, dtype=np.float32).reshape(64, 1)
    expected = buf_2d[:, 0].copy()
    v._cb(buf_2d, 64, None, None)
    buf_2d[:, 0] = 9.0  # mutar el búfer original no debe afectar la copia entregada

    assert len(received) == 1
    chunk, sr = received[0]
    assert sr == 48000
    assert chunk.ndim == 1
    assert chunk.flags["C_CONTIGUOUS"]
    assert np.allclose(chunk, expected)

    # También debe manejar entradas multicanal no contiguas o arreglos 1D
    received.clear()
    buf_stereo = np.arange(32, dtype=np.float32).reshape(16, 2)
    v._cb(buf_stereo, 16, None, None)
    assert received[0][0].ndim == 1
    assert received[0][0].flags["C_CONTIGUOUS"]
    assert np.array_equal(received[0][0], buf_stereo[:, 0])

    received.clear()
    buf_1d = np.arange(16, dtype=np.float32)
    v._cb(buf_1d, 16, None, None)
    assert received[0][0].ndim == 1
    assert np.array_equal(received[0][0], buf_1d)

    # Una excepción en el sink nunca debe tumbar el callback ni impedir feed()
    def failing_sink(_chunk, _sr):
        raise RuntimeError("sink error")

    v.level = 0.0
    v.set_audio_sink(failing_sink)
    v._cb(np.full((64, 1), 0.5, dtype=np.float32), 64, None, None)
    assert v.level > 0.0

    # Alternar set_audio_sink concurrentemente con _cb no debe lanzar errores
    stop = threading.Event()
    errors: list[Exception] = []
    sample_buf = np.zeros((32, 1), dtype=np.float32)

    def cb_loop():
        try:
            while not stop.is_set():
                v._cb(sample_buf, 32, None, None)
        except Exception as exc:
            errors.append(exc)

    t = threading.Thread(target=cb_loop)
    t.start()
    try:
        for i in range(400):
            v.set_audio_sink((lambda _c, _s: None) if i % 2 == 0 else None)
    finally:
        stop.set()
        t.join(timeout=5)
    assert not errors
    v.stop()
