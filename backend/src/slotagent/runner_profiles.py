"""Local Runner profiles: protected credentials, origin binding and explicit replacement."""

import base64
import ctypes
import json
import os
import re
import stat
import tempfile
from contextlib import contextmanager
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, load_pem_private_key

from slotagent import runner_signing
from slotagent.runner_diagnostics import RunnerDiagnosticError

MAX_PROFILE_BYTES = 65536


def profile_root() -> Path:
    if os.name == "nt":
        location = os.environ.get("LOCALAPPDATA")
        if not location or not Path(location).is_absolute():
            raise RunnerDiagnosticError("PROFILE_STORAGE_FAILED")
        return Path(location) / "SlotAgent" / "runner"
    return Path.home() / ".local" / "share" / "slotagent" / "runner"


def origin_id(base_url: str) -> str:
    return str(runner_signing.validate_server_origin(base_url).copy_with(path="/"))


def profile_path(name: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", name):
        raise RunnerDiagnosticError("PROFILE_NAME_INVALID")
    if re.fullmatch(r"(?i:con|prn|aux|nul|com[0-9]|lpt[0-9])", name):
        raise RunnerDiagnosticError("PROFILE_NAME_INVALID")
    return profile_root() / (name.lower() + ".profile")


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


def _dpapi(data: bytes, *, decrypt: bool = False) -> bytes:
    """Windows current-user DPAPI; no UI, no machine-scope or plaintext fallback."""
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    buffer = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    source = _Blob(len(data), buffer)
    output = _Blob()
    function = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    function.argtypes = [
        ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
        wintypes.DWORD, ctypes.POINTER(_Blob),
    ]
    function.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    try:
        if not function(ctypes.byref(source), None, None, None, None, 0x1, ctypes.byref(output)):
            raise RunnerDiagnosticError("PROFILE_STORAGE_FAILED")
        return ctypes.string_at(output.pbData, output.cbData)
    finally:
        if output.pbData:
            if decrypt:
                ctypes.memset(output.pbData, 0, output.cbData)
            kernel.LocalFree(output.pbData)
        ctypes.memset(buffer, 0, len(data))


def _protect(data: bytes) -> bytes:
    if os.name == "nt":
        return b"SAW1" + _dpapi(data)
    if os.name == "posix":
        return b"SAP1" + data  # owner-only directory/file enforced below
    raise RunnerDiagnosticError("PROFILE_STORAGE_FAILED")


def _unprotect(data: bytes) -> bytes:
    if os.name == "nt" and data.startswith(b"SAW1"):
        return _dpapi(data[4:], decrypt=True)
    if os.name == "posix" and data.startswith(b"SAP1"):
        return data[4:]
    raise RunnerDiagnosticError("PROFILE_INVALID")


def _check_path(path: Path, *, directory: bool) -> None:
    meta = path.lstat()
    if stat.S_ISLNK(meta.st_mode) or getattr(meta, "st_file_attributes", 0) & 0x400:
        raise RunnerDiagnosticError("PROFILE_STORAGE_FAILED")
    if not (stat.S_ISDIR(meta.st_mode) if directory else stat.S_ISREG(meta.st_mode)):
        raise RunnerDiagnosticError("PROFILE_STORAGE_FAILED")
    if os.name == "posix" and (meta.st_uid != os.getuid() or meta.st_mode & 0o077):
        raise RunnerDiagnosticError("PROFILE_STORAGE_FAILED")


def _read_profile_bytes(path: Path) -> bytes:
    _check_path(path, directory=False)
    with path.open("rb") as file:
        data = file.read(MAX_PROFILE_BYTES + 1)
    if not data or len(data) > MAX_PROFILE_BYTES:
        raise RunnerDiagnosticError("PROFILE_INVALID")
    return data


@dataclass(frozen=True, repr=False)
class Profile:
    origin: str
    agent_id: int
    token: str
    key: Ed25519PrivateKey

    @property
    def key_id(self) -> str:
        return runner_signing.key_id(self.key.public_key())


def load_profile(name: str, base_url: str) -> Profile:
    origin = origin_id(base_url)
    path = profile_path(name)
    try:
        _check_path(path.parent, directory=True)
        data = json.loads(_unprotect(_read_profile_bytes(path)))
        if (type(data["agent_id"]) is not int or data["agent_id"] < 1
                or not isinstance(data["runner_token"], str) or not isinstance(data["origin"], str)):
            raise ValueError()
        key = load_pem_private_key(base64.b64decode(data["private_key"], validate=True), password=None)
        if not isinstance(key, Ed25519PrivateKey):
            raise ValueError()
        profile = Profile(data["origin"], data["agent_id"], runner_signing.validate_runner_token(data["runner_token"]), key)
        if data["key_id"] != profile.key_id or type(data["version"]) is not int or data["version"] != 1:
            raise ValueError()
    except FileNotFoundError as exc:
        raise RunnerDiagnosticError("PROFILE_NOT_FOUND") from exc
    except RunnerDiagnosticError as exc:
        if exc.code == "PROFILE_STORAGE_FAILED":
            raise
        raise RunnerDiagnosticError("PROFILE_INVALID") from exc
    except (OSError, ValueError, TypeError, KeyError, UnsupportedAlgorithm, OverflowError, RecursionError) as exc:
        raise RunnerDiagnosticError("PROFILE_INVALID") from exc
    if profile.origin != origin:
        raise RunnerDiagnosticError("PROFILE_ORIGIN_MISMATCH")
    return profile


@contextmanager
def profile_slot(name: str, *, replace: bool):
    """Reject an existing profile unless explicit replacement; lock before code exchange."""
    path = profile_path(name)
    try:
        path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        _check_path(path.parent, directory=True)
        lock = path.with_suffix(".lock")
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
    except FileExistsError as exc:
        raise RunnerDiagnosticError("PROFILE_BUSY") from exc
    except OSError as exc:
        raise RunnerDiagnosticError("PROFILE_STORAGE_FAILED") from exc
    try:
        if path.exists() or path.is_symlink():
            _check_path(path, directory=False)
            if not replace:
                raise RunnerDiagnosticError("PROFILE_EXISTS")
        # Verify protection before consuming a one-time connection code.
        if _unprotect(_protect(b"slotagent-probe")) != b"slotagent-probe":
            raise RunnerDiagnosticError("PROFILE_STORAGE_FAILED")
        yield path
    finally:
        lock.unlink(missing_ok=True)


def _atomic_write(path: Path, data: bytes) -> None:
    fd, name = tempfile.mkstemp(prefix=".runner-", dir=path.parent)
    temp = Path(name)
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def save_profile(path: Path, profile: Profile) -> None:
    """Called under profile_slot; preserve old protected bytes on replacement."""
    pem = profile.key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
    data = _protect(json.dumps({
        "version": 1, "origin": profile.origin, "agent_id": profile.agent_id,
        "runner_token": profile.token, "key_id": profile.key_id,
        "private_key": base64.b64encode(pem).decode("ascii"),
    }).encode("utf-8"))
    if path.exists():
        previous = _read_profile_bytes(path)
        archive = path.with_name(f"{path.stem}.{uuid4().hex}.previous.profile")
        _atomic_write(archive, previous)
    _atomic_write(path, data)
