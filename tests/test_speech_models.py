from __future__ import annotations

import email.message
import hashlib
import io
import os
import tarfile
import threading
import urllib.request
from dataclasses import replace
from pathlib import Path

import pytest

from mirada import speech_models
from mirada.speech_models import (
    MODELS,
    DownloadCancelled,
    ModelSpec,
    _HttpsOnlyRedirectHandler,
    delete_model,
    download_model,
    is_model_installed,
    model_path,
    models_dir,
    resolve_speech_lang,
    safe_extract_tar,
)


class _FakeResponse:
    def __init__(self, data: bytes, url: str, chunk_size: int = 64, send_length: bool = True) -> None:
        self._buf = io.BytesIO(data)
        self._url = url
        self._chunk_size = chunk_size
        self.headers = {"Content-Length": str(len(data))} if send_length else {}

    def geturl(self) -> str:
        return self._url

    def read(self, n: int = -1) -> bytes:
        size = self._chunk_size if n < 0 else min(n, self._chunk_size)
        return self._buf.read(size)

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *_args: object) -> None:
        return None


def _build_model_tar_bz2(root_name: str | None, files: dict[str, bytes] | None = None) -> bytes:
    if files is None:
        files = {
            "encoder.onnx": b"encoder-bytes-" * 20,
            "decoder.onnx": b"decoder-bytes-" * 15,
            "joiner.onnx": b"joiner-bytes-" * 10,
            "tokens.txt": b"a 0\nb 1\n",
        }
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:bz2") as tf:
        if root_name:
            dir_info = tarfile.TarInfo(name=root_name)
            dir_info.type = tarfile.DIRTYPE
            dir_info.mode = 0o755
            tf.addfile(dir_info)
        for fname, payload in files.items():
            member_name = f"{root_name}/{fname}" if root_name else fname
            info = tarfile.TarInfo(name=member_name)
            info.size = len(payload)
            info.mode = 0o644
            tf.addfile(info, io.BytesIO(payload))
    return buf.getvalue()


def _write_malicious_tar_bz2(path: Path, build_fn) -> None:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:bz2") as tf:
        build_fn(tf)
    path.write_bytes(buf.getvalue())


def test_catalog_and_lang_resolution(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    assert models_dir() == tmp_path / "xdg" / "mirada" / "models"

    assert set(MODELS.keys()) == {"en", "es"}
    for lang, spec in MODELS.items():
        assert isinstance(spec, ModelSpec)
        assert spec.lang == lang
        assert spec.url.startswith("https://")
        assert len(spec.sha256) == 64
        int(spec.sha256, 16)
        assert spec.size_mb > 0
        assert spec.model_type == "zipformer2"
        assert (spec.encoder, spec.decoder, spec.joiner, spec.tokens) == (
            "encoder.onnx",
            "decoder.onnx",
            "joiner.onnx",
            "tokens.txt",
        )

    assert resolve_speech_lang("auto", "en") == "en"
    assert resolve_speech_lang("auto", "es") == "es"
    assert resolve_speech_lang("en", "es") == "en"
    assert resolve_speech_lang("es", "en") == "es"
    assert resolve_speech_lang("unknown", "en") == "en"
    assert resolve_speech_lang("unknown", "fr") == "es"

    assert is_model_installed("unknown") is False
    with pytest.raises(ValueError):
        model_path("unknown")
    with pytest.raises(ValueError):
        download_model("unknown")


def test_download_extract_install_and_delete(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    spec = MODELS["en"]
    archive_bytes = _build_model_tar_bz2(spec.id)
    digest = hashlib.sha256(archive_bytes).hexdigest()
    monkeypatch.setitem(MODELS, "en", replace(spec, sha256=digest))

    monkeypatch.setattr(
        speech_models.urllib.request,
        "urlopen",
        lambda url, timeout=30: _FakeResponse(archive_bytes, url, chunk_size=64),
    )

    assert is_model_installed("en") is False
    progress: list[tuple[int, int]] = []
    installed_path = download_model("en", on_progress=lambda done, total: progress.append((done, total)))

    assert installed_path == model_path("en")
    assert is_model_installed("en") is True
    assert (installed_path / "tokens.txt").read_bytes() == b"a 0\nb 1\n"

    assert len(progress) >= 2
    assert all(t == len(archive_bytes) for _, t in progress)
    assert [d for d, _ in progress] == sorted(d for d, _ in progress)
    assert len({d for d, _ in progress}) == len(progress)
    assert progress[-1] == (len(archive_bytes), len(archive_bytes))

    # Ningún archivo temporal o directorio oculto debe quedar en models_dir()
    entries = list(models_dir().iterdir())
    assert entries == [installed_path]

    # Re-descargar sobre una instalación existente reemplaza limpiamente sin dejar restos
    updated_bytes = _build_model_tar_bz2(
        spec.id,
        {
            "encoder.onnx": b"new-enc",
            "decoder.onnx": b"new-dec",
            "joiner.onnx": b"new-joi",
            "tokens.txt": b"new-tok",
        },
    )
    monkeypatch.setitem(MODELS, "en", replace(spec, sha256=hashlib.sha256(updated_bytes).hexdigest()))
    monkeypatch.setattr(
        speech_models.urllib.request,
        "urlopen",
        lambda url, timeout=30: _FakeResponse(updated_bytes, url, chunk_size=64),
    )
    download_model("en")
    assert (installed_path / "tokens.txt").read_bytes() == b"new-tok"
    assert list(models_dir().iterdir()) == [installed_path]

    delete_model("en")
    assert is_model_installed("en") is False
    assert not installed_path.exists()
    delete_model("en")  # idempotente


def test_download_rejects_bad_sha256_cancel_and_tarslip_without_leftovers(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    spec = MODELS["en"]
    valid_bytes = _build_model_tar_bz2(spec.id)
    valid_sha = hashlib.sha256(valid_bytes).hexdigest()

    # 1a. URL no HTTPS rechazada antes de abrir red
    monkeypatch.setitem(MODELS, "en", replace(spec, url="http://example.com/model.tar.bz2", sha256=valid_sha))
    called = False

    def _fail_if_called(*_args, **_kwargs):
        nonlocal called
        called = True
        return _FakeResponse(valid_bytes, "http://example.com/model.tar.bz2")

    monkeypatch.setattr(speech_models.urllib.request, "urlopen", _fail_if_called)
    with pytest.raises(ValueError):
        download_model("en")
    assert called is False
    assert is_model_installed("en") is False

    # 1b. Redirección de HTTPS a HTTP rechazada
    monkeypatch.setitem(MODELS, "en", replace(spec, sha256=valid_sha))
    monkeypatch.setattr(
        speech_models.urllib.request,
        "urlopen",
        lambda url, timeout=30: _FakeResponse(valid_bytes, "http://insecure.example.com/m.tar.bz2"),
    )
    with pytest.raises(ValueError):
        download_model("en")
    assert not models_dir().exists() or list(models_dir().iterdir()) == []

    # 2a. SHA-256 incorrecto sin instalación previa
    monkeypatch.setitem(MODELS, "en", replace(spec, sha256="0" * 64))
    monkeypatch.setattr(
        speech_models.urllib.request,
        "urlopen",
        lambda url, timeout=30: _FakeResponse(valid_bytes, url),
    )
    with pytest.raises(ValueError):
        download_model("en")
    assert is_model_installed("en") is False
    assert list(models_dir().iterdir()) == []

    # 2b. Instalar modelo válido y luego fallar re-descarga por SHA-256: debe preservar el existente
    monkeypatch.setitem(MODELS, "en", replace(spec, sha256=valid_sha))
    download_model("en")
    assert is_model_installed("en") is True
    installed_dir = model_path("en")
    (installed_dir / "tokens.txt").write_bytes(b"original-tokens")

    monkeypatch.setitem(MODELS, "en", replace(spec, sha256="f" * 64))
    with pytest.raises(ValueError):
        download_model("en")
    assert is_model_installed("en") is True
    assert (installed_dir / "tokens.txt").read_bytes() == b"original-tokens"
    assert list(models_dir().iterdir()) == [installed_dir]

    # 2c. Si falla os.replace al reemplazar la instalación existente, se restaura el respaldo
    monkeypatch.setitem(MODELS, "en", replace(spec, sha256=valid_sha))
    real_replace = os.replace
    replace_calls = 0

    def _failing_second_replace(src, dst):
        nonlocal replace_calls
        replace_calls += 1
        if replace_calls == 2:
            raise OSError("disk full during swap")
        return real_replace(src, dst)

    monkeypatch.setattr(speech_models.os, "replace", _failing_second_replace)
    with pytest.raises(OSError):
        download_model("en")
    monkeypatch.setattr(speech_models.os, "replace", real_replace)
    assert is_model_installed("en") is True
    assert (installed_dir / "tokens.txt").read_bytes() == b"original-tokens"
    assert list(models_dir().iterdir()) == [installed_dir]

    # 3a. Cancelación previa
    delete_model("en")
    ev = threading.Event()
    ev.set()
    with pytest.raises(DownloadCancelled):
        download_model("en", cancel=ev)
    assert is_model_installed("en") is False
    assert list(models_dir().iterdir()) == []

    # 3b. Cancelación a mitad de descarga
    ev2 = threading.Event()

    def _cancel_midstream(_done: int, _total: int) -> None:
        ev2.set()

    with pytest.raises(DownloadCancelled):
        download_model("en", on_progress=_cancel_midstream, cancel=ev2)
    assert is_model_installed("en") is False
    assert list(models_dir().iterdir()) == []

    # 3c. Archivo tar válido con SHA correcto pero faltando un archivo requerido del modelo
    incomplete_bytes = _build_model_tar_bz2(spec.id, {"encoder.onnx": b"e", "tokens.txt": b"t"})
    monkeypatch.setitem(MODELS, "en", replace(spec, sha256=hashlib.sha256(incomplete_bytes).hexdigest()))
    monkeypatch.setattr(
        speech_models.urllib.request,
        "urlopen",
        lambda url, timeout=30: _FakeResponse(incomplete_bytes, url),
    )
    with pytest.raises(ValueError):
        download_model("en")
    assert is_model_installed("en") is False
    assert list(models_dir().iterdir()) == []

    # 4. TarSlip y tipos peligrosos rechazados sin escribir archivos fuera ni dentro de dest
    outside_marker = tmp_path / "escape.txt"
    abs_marker = tmp_path / "abs_escape.txt"

    def _add_traversal(tf: tarfile.TarFile) -> None:
        ok = tarfile.TarInfo("ok/tokens.txt")
        ok.size = 2
        tf.addfile(ok, io.BytesIO(b"ok"))
        bad = tarfile.TarInfo("../escape.txt")
        bad.size = 3
        tf.addfile(bad, io.BytesIO(b"bad"))

    def _add_nested_traversal(tf: tarfile.TarFile) -> None:
        bad = tarfile.TarInfo("a/../../escape.txt")
        bad.size = 3
        tf.addfile(bad, io.BytesIO(b"bad"))

    def _add_absolute(tf: tarfile.TarFile) -> None:
        bad = tarfile.TarInfo(str(abs_marker))
        bad.size = 3
        tf.addfile(bad, io.BytesIO(b"bad"))

    def _add_symlink(tf: tarfile.TarFile) -> None:
        bad = tarfile.TarInfo("link")
        bad.type = tarfile.SYMTYPE
        bad.linkname = str(tmp_path)
        tf.addfile(bad)

    def _add_hardlink(tf: tarfile.TarFile) -> None:
        bad = tarfile.TarInfo("hard")
        bad.type = tarfile.LNKTYPE
        bad.linkname = "ok/tokens.txt"
        tf.addfile(bad)

    def _add_fifo(tf: tarfile.TarFile) -> None:
        bad = tarfile.TarInfo("pipe")
        bad.type = tarfile.FIFOTYPE
        tf.addfile(bad)

    def _add_device(tf: tarfile.TarFile) -> None:
        bad = tarfile.TarInfo("dev")
        bad.type = tarfile.CHRTYPE
        tf.addfile(bad)

    for idx, builder in enumerate(
        (_add_traversal, _add_nested_traversal, _add_absolute, _add_symlink, _add_hardlink, _add_fifo, _add_device)
    ):
        archive = tmp_path / f"bad_{idx}.tar.bz2"
        dest = tmp_path / f"dest_{idx}"
        _write_malicious_tar_bz2(archive, builder)
        with pytest.raises(ValueError):
            safe_extract_tar(archive, dest)
        assert not outside_marker.exists()
        assert not abs_marker.exists()
        assert not dest.exists() or list(dest.iterdir()) == []


def test_https_only_redirect_handler_and_opener(tmp_path, monkeypatch):
    handler = _HttpsOnlyRedirectHandler()
    req = urllib.request.Request("https://github.com/k2-fsa/sherpa-onnx/model.tar.bz2")

    for bad_url in (
        "http://insecure.example.com/model.tar.bz2",
        "ftp://files.example.com/model.tar.bz2",
    ):
        fp = io.BytesIO(b"redirect")
        with pytest.raises(ValueError, match="HTTPS"):
            handler.redirect_request(req, fp, 302, "Found", {}, bad_url)
        assert fp.closed is True

        # También bloquea saltos intermedios dentro de OpenerDirector antes de abrir HTTP/FTP
        opener = urllib.request.build_opener(handler)
        headers = email.message.Message()
        headers["Location"] = bad_url
        hop_fp = io.BytesIO(b"redirect")
        with pytest.raises(ValueError, match="HTTPS"):
            opener.error("https", req, hop_fp, 302, "Found", headers)
        assert hop_fp.closed is True

    allowed_url = "https://objects.githubusercontent.com/model.tar.bz2"
    fp_ok = io.BytesIO(b"redirect")
    redirected_req = handler.redirect_request(req, fp_ok, 302, "Found", {}, allowed_url)
    assert redirected_req is not None
    assert redirected_req.full_url == allowed_url

    # Con urllib.request.urlopen sin parchear, download_model usa build_opener(_HttpsOnlyRedirectHandler)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    spec = MODELS["en"]
    valid_bytes = _build_model_tar_bz2(spec.id)
    monkeypatch.setitem(MODELS, "en", replace(spec, sha256=hashlib.sha256(valid_bytes).hexdigest()))
    seen_handlers: list[object] = []

    class _FakeOpener:
        def open(self, url: str, timeout: int = 30) -> _FakeResponse:
            return _FakeResponse(valid_bytes, url)

    def _fake_build_opener(*handlers: object) -> _FakeOpener:
        seen_handlers.extend(handlers)
        return _FakeOpener()

    monkeypatch.setattr(speech_models.urllib.request, "build_opener", _fake_build_opener)
    installed = download_model("en")
    assert installed == model_path("en")
    assert is_model_installed("en") is True
    assert any(isinstance(h, _HttpsOnlyRedirectHandler) for h in seen_handlers)
