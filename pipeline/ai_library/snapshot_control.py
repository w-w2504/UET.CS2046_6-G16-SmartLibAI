"""Shared, cross-process coordination for the single-worker snapshot store."""

from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import tempfile
from threading import local
from time import monotonic, sleep


ID = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
_locks = local()


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def snapshot_directory(root: Path, sid: str) -> Path:
    if not isinstance(sid, str) or not ID.fullmatch(sid):
        raise ValueError("snapshot_id không hợp lệ")
    directory = root.resolve() / sid
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError(f"Không tìm thấy thư mục snapshot an toàn: {sid}")
    return directory


def read_json(path: Path, default=None):
    if path.is_symlink():
        raise ValueError(f"Không đọc tệp điều khiển qua symlink: {path.name}")
    if not path.exists():
        return default
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Tệp điều khiển không hợp lệ: {path.name}")
    return value


def atomic_json(path: Path, value: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise ValueError(f"Không ghi tệp điều khiển qua symlink: {path.name}")
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def active_id(control: Path):
    pointer = read_json(control / "active.json", {})
    # Match SnapshotService's backwards-compatible pointer resolution exactly.
    sid = pointer.get("active_snapshot_id") or pointer.get("snapshot_id")
    if sid is not None and (not isinstance(sid, str) or not ID.fullmatch(sid)):
        raise ValueError("Con trỏ active không hợp lệ")
    return sid


@contextmanager
def file_lock(path: Path, *, shared=False, timeout=10):
    """OS locks also protect API readers from another CLI/container's remove.

    Windows byte locks serialize readers; POSIX permits shared readers. Nested
    acquisition in the same thread reuses the lock and never upgrades it.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    key = str(path.absolute())
    held = getattr(_locks, "held", None)
    if held is None:
        held = _locks.held = {}
    if key in held:
        if held[key] and not shared:
            raise RuntimeError("Không nâng khóa đọc thành khóa ghi")
        yield
        return
    if path.is_symlink():
        raise ValueError("Tệp khóa không được là symlink")
    stream = path.open("a+b")
    locked = False
    try:
        if os.name == "nt":
            import msvcrt
            if stream.seek(0, 2) == 0:
                stream.write(b"\0")
                stream.flush()
            def acquire():
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            def release():
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            def acquire():
                fcntl.flock(stream, (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | fcntl.LOCK_NB)
            def release():
                fcntl.flock(stream, fcntl.LOCK_UN)
        deadline = monotonic() + timeout
        while True:
            try:
                acquire()
                locked = True
                break
            except OSError as error:
                if monotonic() >= deadline:
                    raise TimeoutError("Snapshot đang được sử dụng hoặc đang chuyển phiên bản") from error
                sleep(min(0.05, max(0, deadline - monotonic())))
        held[key] = shared
        yield
    finally:
        held.pop(key, None)
        try:
            if locked:
                release()
        finally:
            stream.close()


def control_lock(control: Path):
    return file_lock(control / "locks" / "control.lock")


def snapshot_lease(control: Path, sid: str, *, exclusive=False, timeout=10):
    if not isinstance(sid, str) or not ID.fullmatch(sid):
        raise ValueError("snapshot_id không hợp lệ")
    return file_lock(control / "locks" / f"{sid}.lock", shared=not exclusive, timeout=timeout)


def registry(control: Path):
    value = read_json(control / "snapshots_registry.json", {"schema_version": 1, "snapshots": {}})
    if value.get("schema_version") != 1 or not isinstance(value.get("snapshots"), dict):
        raise ValueError("Registry snapshot không hợp lệ")
    sid = active_id(control)
    for key, entry in value["snapshots"].items():
        if not isinstance(entry, dict):
            raise ValueError("Bản ghi registry không hợp lệ")
        if key == sid:
            entry["state"] = "active"
        elif entry.get("state") == "active":
            entry["state"] = "retired"
    return value


def pending_request(control: Path):
    request = read_json(control / "activation_request.json")
    result = read_json(control / "activation_result.json", {})
    if request and request.get("operation_id") != result.get("operation_id"):
        return request
    return None
