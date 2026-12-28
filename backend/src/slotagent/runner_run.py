"""Drain available Runner work, recovering signed submissions before new leases."""

import hashlib
import os
import stat
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from slotagent import runner_signing
from slotagent.runner_diagnostics import RunnerDiagnosticError
from slotagent.runner_execute import main as execute_main
from slotagent.runner_execute import run_once
from slotagent.runner_profiles import origin_id, profile_root


def _check_local(path: Path, *, directory: bool) -> None:
    info = path.lstat()
    if (stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400
            or not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode))
            or (os.name == "posix" and (info.st_uid != os.getuid() or info.st_mode & 0o077))):
        raise RunnerDiagnosticError("OUTBOX_UNSAFE")


def outbox_scope(base_url, key, root=None) -> Path:
    """Isolate saved results by validated server origin and signing identity."""
    identity = origin_id(base_url) + "\n" + runner_signing.key_id(key.public_key())
    if root is None:
        data = profile_root()
        data.mkdir(parents=True, mode=0o700, exist_ok=True)
        _check_local(data, directory=True)
        root = data / "outbox"
    else:
        root = Path(root)
    root.mkdir(parents=True, mode=0o700, exist_ok=True)
    _check_local(root, directory=True)
    scope = root / hashlib.sha256(identity.encode("utf-8")).hexdigest()
    scope.mkdir(mode=0o700, exist_ok=True)
    _check_local(scope, directory=True)
    return scope


@contextmanager
def _exclusive_run(scope):
    """Hold an OS lock, automatically released even when the process crashes."""
    path = scope / ".run.lock"
    if path.exists() or path.is_symlink():
        _check_local(path, directory=False)
    with os.fdopen(os.open(path, os.O_CREAT | os.O_RDWR, 0o600), "r+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RunnerDiagnosticError("OUTBOX_BUSY") from exc
        # Closing the descriptor releases the lock. Never unlink the lock file.
        yield


def run_all(base_url, key, execute_work, *, request=None, root=None, max_jobs=None):
    """Recover pending files, then execute sequentially until no work or a limit."""
    if max_jobs is not None and (type(max_jobs) is not int or max_jobs < 1):
        raise ValueError("max_jobs must be positive")
    scope = outbox_scope(base_url, key, root)
    recovered = submitted = 0

    def finish(path, receipt):
        archive = path.with_name(path.name.removesuffix(".pending.json") + ".submitted.json")
        if archive.exists() or archive.is_symlink():
            raise RunnerDiagnosticError("OUTBOX_UNSAFE")
        path.rename(archive)
        print(f"Submitted trial {receipt['trial_id']} (receipt {receipt['receipt_id']}).")

    with _exclusive_run(scope):
        pending = sorted(scope.glob("*.pending.json"))
        for path in pending:
            _check_local(path, directory=False)
            receipt = run_once(base_url, path, key, execute_work, request=request)
            if receipt is None:
                raise RunnerDiagnosticError("OUTBOX_INVALID")
            finish(path, receipt)
            recovered += 1

        while max_jobs is None or submitted < max_jobs:
            path = scope / f"{uuid4().hex}.pending.json"
            if path.exists() or path.is_symlink():
                raise RunnerDiagnosticError("OUTBOX_UNSAFE")
            receipt = run_once(base_url, path, key, execute_work, request=request)
            if receipt is None:
                print("No work available")
                break
            finish(path, receipt)
            submitted += 1

    print(f"Run complete: recovered {recovered}, submitted {submitted}.")
    return {"recovered": recovered, "submitted": submitted}


def main(argv=None):
    return execute_main(argv, batch=True)


if __name__ == "__main__":
    raise SystemExit(main())
