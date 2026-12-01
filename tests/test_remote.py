import json
import urllib.error
import urllib.request

import pytest

QtCore = pytest.importorskip("PySide6.QtCore")

from mirada.remote import RemoteBridge  # noqa: E402

TOKEN = "t" * 22


@pytest.fixture
def bridge():
    b = RemoteBridge()
    url = b.start(0, TOKEN, host="127.0.0.1")
    assert url.startswith("http://"), url
    b.base = f"http://127.0.0.1:{b.port}"
    yield b
    b.stop()


def _req(url, method="GET"):
    return urllib.request.urlopen(urllib.request.Request(url, method=method), timeout=5)


def test_rejects_without_token(bridge):
    for path in ("/", "/?t=malo", "/api/state?t="):
        with pytest.raises(urllib.error.HTTPError) as e:
            _req(bridge.base + path)
        assert e.value.code == 403


def test_page_and_state(bridge):
    assert b"Mirada" in _req(f"{bridge.base}/?t={TOKEN}").read()
    bridge.state["speed"] = 42
    assert json.loads(_req(f"{bridge.base}/api/state?t={TOKEN}").read())["speed"] == 42


def test_page_english(bridge):
    bridge.lang = "en"
    page = _req(f"{bridge.base}/?t={TOKEN}").read().decode()
    assert '<html lang="en">' in page
    assert "Pause / resume" in page
    assert "Prompter closed" in page


def test_command_emits_signal(bridge):
    got = []
    bridge.command.connect(lambda c, i: got.append((c, i)))
    app = QtCore.QCoreApplication.instance() or QtCore.QCoreApplication([])
    _req(f"{bridge.base}/api/cmd?t={TOKEN}&c=section&i=2", "POST")
    # La señal viene del hilo del servidor: llega al procesar eventos de Qt.
    app.processEvents()
    assert got == [("section", 2)]


def test_unknown_command_rejected(bridge):
    with pytest.raises(urllib.error.HTTPError) as e:
        _req(f"{bridge.base}/api/cmd?t={TOKEN}&c=rm", "POST")
    assert e.value.code == 400


def test_port_conflict_sets_error_not_url(bridge):
    assert bridge.error == ""
    conflict = RemoteBridge()
    try:
        url_es = conflict.start(bridge.port, TOKEN, host="127.0.0.1", lang="es")
        assert url_es == ""
        assert conflict.server is None
        assert f"No se pudo abrir el puerto {bridge.port}:" in conflict.error

        url_en = conflict.start(bridge.port, TOKEN, host="127.0.0.1", lang="en")
        assert url_en == ""
        assert conflict.server is None
        assert f"Could not open port {bridge.port}:" in conflict.error

        conflict.stop()
        assert conflict.error == ""
    finally:
        conflict.stop()


def test_page_disconnect_notice_localized(bridge):
    page_es = _req(f"{bridge.base}/?t={TOKEN}").read().decode()
    assert "if(!r.ok)throw 0;" in page_es
    assert json.dumps("Sin conexión con Mirada") in page_es

    bridge.lang = "en"
    page_en = _req(f"{bridge.base}/?t={TOKEN}").read().decode()
    assert json.dumps("Disconnected from Mirada") in page_en
