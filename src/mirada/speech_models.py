"""Catálogo de modelos de voz y descarga segura verificada por SHA-256, sin dependencias de Qt."""
from __future__ import annotations

import hashlib
import os
import shutil
import tarfile
import tempfile
import threading
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

_CHUNK_SIZE = 65536
_STDLIB_URLOPEN = urllib.request.urlopen


class _HttpsOnlyRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Rechaza redirecciones fuera de HTTPS antes de abrir el siguiente salto."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not isinstance(newurl, str) or not newurl.startswith("https://"):
            if fp is not None:
                fp.close()
            raise ValueError(f"Insecure redirect URL (HTTPS required): {newurl!r}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open_model_url(url: str):
    if urllib.request.urlopen is _STDLIB_URLOPEN:
        return urllib.request.build_opener(_HttpsOnlyRedirectHandler()).open(url, timeout=30)
    return urllib.request.urlopen(url, timeout=30)


class DownloadCancelled(Exception):
    """Se lanza cuando el usuario cancela la descarga del modelo."""


@dataclass(frozen=True)
class ModelSpec:
    lang: str
    id: str
    name: str
    url: str
    sha256: str
    size_mb: int
    model_type: str
    encoder: str
    decoder: str
    joiner: str
    tokens: str


MODELS: dict[str, ModelSpec] = {
    "en": ModelSpec(
        lang="en",
        id="sherpa-onnx-streaming-zipformer-en-kroko-2025-08-06",
        name="English (Kroko Zipformer, 55 MB)",
        url=(
            "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
            "sherpa-onnx-streaming-zipformer-en-kroko-2025-08-06.tar.bz2"
        ),
        sha256="c8676e5ff9ac2a85296e53ee0fd4d5fb1db6770e7a7647166eeafe349ade6834",
        size_mb=55,
        model_type="zipformer2",
        encoder="encoder.onnx",
        decoder="decoder.onnx",
        joiner="joiner.onnx",
        tokens="tokens.txt",
    ),
    "es": ModelSpec(
        lang="es",
        id="sherpa-onnx-streaming-zipformer-es-kroko-2025-08-06",
        name="Español (Kroko Zipformer, 119 MB)",
        url=(
            "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
            "sherpa-onnx-streaming-zipformer-es-kroko-2025-08-06.tar.bz2"
        ),
        sha256="31b2230a95d23290b308b393da930015a4b2105cb3abb9367aed35f7fcf29cf1",
        size_mb=119,
        model_type="zipformer2",
        encoder="encoder.onnx",
        decoder="decoder.onnx",
        joiner="joiner.onnx",
        tokens="tokens.txt",
    ),
}


def models_dir() -> Path:
    """Devuelve el directorio XDG donde se almacenan los modelos locales."""
    base = os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share")
    return Path(base) / "mirada" / "models"


def resolve_speech_lang(speech_lang: str, ui_lang: str) -> str:
    """Resuelve el idioma efectivo de reconocimiento ('en' o 'es')."""
    candidate = ui_lang if speech_lang == "auto" or speech_lang not in MODELS else speech_lang
    return "en" if candidate == "en" else "es"


def _get_spec(lang: str) -> ModelSpec:
    spec = MODELS.get(lang)
    if spec is None:
        raise ValueError(f"Unsupported speech language: {lang!r}")
    return spec


def _required_files(spec: ModelSpec) -> tuple[str, str, str, str]:
    return (spec.encoder, spec.decoder, spec.joiner, spec.tokens)


def _has_model_files(path: Path, spec: ModelSpec) -> bool:
    return path.is_dir() and all(
        (path / name).is_file() and not (path / name).is_symlink() for name in _required_files(spec)
    )


def model_path(lang: str) -> Path:
    """Devuelve la ruta de instalación del modelo para `lang`."""
    return models_dir() / _get_spec(lang).id


def is_model_installed(lang: str) -> bool:
    """Comprueba si el modelo para `lang` tiene todos sus archivos instalados."""
    spec = MODELS.get(lang)
    if spec is None:
        return False
    return _has_model_files(models_dir() / spec.id, spec)


def delete_model(lang: str) -> None:
    """Elimina el modelo instalado para `lang` si existe."""
    path = model_path(lang)
    if path.is_symlink():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)
    elif path.exists():
        path.unlink()


def _validate_tar_member(member: tarfile.TarInfo, dest_resolved: Path) -> Path:
    if member.issym() or member.islnk() or member.isdev() or member.isfifo():
        raise ValueError(f"Unsafe tar member type: {member.name!r}")
    if not (member.isdir() or member.isreg()):
        raise ValueError(f"Unsupported tar member type: {member.name!r}")
    name = member.name
    if not name or "\x00" in name or "\\" in name or name.startswith("/") or os.path.isabs(name):
        raise ValueError(f"Unsafe tar member path: {name!r}")
    if ".." in name.split("/") or ".." in PurePosixPath(name).parts:
        raise ValueError(f"Path traversal in tar member: {name!r}")
    target = (dest_resolved / name).resolve()
    if not target.is_relative_to(dest_resolved):
        raise ValueError(f"Tar member escapes destination: {name!r}")
    if member.isreg() and target == dest_resolved:
        raise ValueError(f"Regular file cannot overwrite destination root: {name!r}")
    return target


def _ensure_no_symlink_parents(dest_resolved: Path, target: Path) -> None:
    cur = dest_resolved
    for part in target.relative_to(dest_resolved).parts[:-1]:
        cur = cur / part
        if cur.is_symlink():
            raise ValueError(f"Refusing to traverse symlink inside destination: {cur}")


def safe_extract_tar(archive: Path, dest: Path) -> None:
    """Extrae un archivo tar verificando contra TarSlip, enlaces y archivos especiales."""
    dest_resolved = dest.resolve()
    with tarfile.open(archive, "r:*") as tf:
        members = tf.getmembers()
        validated = [(member, _validate_tar_member(member, dest_resolved)) for member in members]

        dest_resolved.mkdir(parents=True, exist_ok=True)
        for member, target in validated:
            _ensure_no_symlink_parents(dest_resolved, target)
            if member.isdir():
                if target == dest_resolved:
                    continue
                if target.is_symlink() or (target.exists() and not target.is_dir()):
                    raise ValueError(f"Invalid directory target: {target}")
                target.mkdir(parents=True, exist_ok=True)
                continue

            if target.is_symlink() or target.is_dir():
                raise ValueError(f"Invalid file target: {target}")
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.resolve().is_relative_to(dest_resolved):
                raise ValueError(f"Resolved target escapes destination: {member.name!r}")
            src = tf.extractfile(member)
            if src is None:
                raise ValueError(f"Could not read tar member payload: {member.name!r}")
            with src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)


def _parse_content_length(headers: object) -> int:
    if headers is None or not hasattr(headers, "get"):
        return 0
    raw = headers.get("Content-Length")
    if raw is None:
        raw = headers.get("content-length")
    if raw is None:
        return 0
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return 0
    return val if val > 0 else 0


def _find_model_dir(extract_root: Path, spec: ModelSpec) -> Path:
    if _has_model_files(extract_root, spec):
        return extract_root
    preferred = extract_root / spec.id
    if _has_model_files(preferred, spec):
        return preferred
    for root, dirs, _ in os.walk(extract_root):
        dirs.sort()
        candidate = Path(root)
        if _has_model_files(candidate, spec):
            return candidate
    raise ValueError(f"Downloaded archive for {spec.lang!r} is missing required model files")


def download_model(
    lang: str,
    on_progress: Callable[[int, int], None] | None = None,
    cancel: threading.Event | None = None,
) -> Path:
    """Descarga por HTTPS, verifica SHA-256, extrae e instala atómicamente el modelo."""
    spec = _get_spec(lang)
    if not spec.url.startswith("https://"):
        raise ValueError(f"Insecure model URL (HTTPS required): {spec.url!r}")
    if cancel is not None and cancel.is_set():
        raise DownloadCancelled()

    root = models_dir()
    root.mkdir(parents=True, exist_ok=True)
    dest_dir = root / spec.id

    archive_tmp: Path | None = None
    extract_tmp: Path | None = None
    backup_parent: Path | None = None
    try:
        with _open_model_url(spec.url) as resp:
            geturl = getattr(resp, "geturl", None)
            final_url = geturl() if callable(geturl) else None
            if isinstance(final_url, str) and not final_url.startswith("https://"):
                raise ValueError(f"Insecure redirect URL (HTTPS required): {final_url!r}")

            total = _parse_content_length(getattr(resp, "headers", None))
            fd, tmp_name = tempfile.mkstemp(dir=root, prefix=f".{spec.id}-", suffix=".tar.bz2.tmp")
            archive_tmp = Path(tmp_name)
            try:
                out_file = os.fdopen(fd, "wb")
            except BaseException:
                os.close(fd)
                raise

            hasher = hashlib.sha256()
            downloaded = 0
            with out_file:
                while True:
                    if cancel is not None and cancel.is_set():
                        raise DownloadCancelled()
                    chunk = resp.read(_CHUNK_SIZE)
                    if not chunk:
                        break
                    if cancel is not None and cancel.is_set():
                        raise DownloadCancelled()
                    out_file.write(chunk)
                    hasher.update(chunk)
                    downloaded += len(chunk)
                    if on_progress is not None:
                        on_progress(downloaded, total)

        if cancel is not None and cancel.is_set():
            raise DownloadCancelled()

        digest = hasher.hexdigest().lower()
        expected = spec.sha256.lower()
        if digest != expected:
            raise ValueError(f"SHA-256 mismatch for {spec.id}: expected {expected}, got {digest}")

        extract_tmp = Path(tempfile.mkdtemp(dir=root, prefix=f".{spec.id}-extract-"))
        safe_extract_tar(archive_tmp, extract_tmp)
        src_dir = _find_model_dir(extract_tmp, spec)

        if cancel is not None and cancel.is_set():
            raise DownloadCancelled()

        backup_dir: Path | None = None
        if dest_dir.exists() or dest_dir.is_symlink():
            backup_parent = Path(tempfile.mkdtemp(dir=root, prefix=f".{spec.id}-bak-"))
            backup_dir = backup_parent / dest_dir.name
            os.replace(dest_dir, backup_dir)

        try:
            os.replace(src_dir, dest_dir)
        except BaseException:
            if backup_dir is not None and (backup_dir.exists() or backup_dir.is_symlink()) and not dest_dir.exists():
                os.replace(backup_dir, dest_dir)
            raise

        return dest_dir
    finally:
        if archive_tmp is not None:
            archive_tmp.unlink(missing_ok=True)
        if extract_tmp is not None and extract_tmp.exists():
            shutil.rmtree(extract_tmp, ignore_errors=True)
        if backup_parent is not None and backup_parent.exists():
            shutil.rmtree(backup_parent, ignore_errors=True)
