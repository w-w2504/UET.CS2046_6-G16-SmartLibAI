"""Operator commands: validate offline, request API activation, remove safely."""

from pathlib import Path
import shutil
from time import monotonic, sleep
from uuid import uuid4

from ai_library.snapshot_control import (
    active_id, atomic_json, control_lock, pending_request, read_json, registry,
    snapshot_directory, snapshot_lease, utc_now,
)
from ai_library.snapshot_validation import validate_snapshot_directory


def validate_snapshot(root: Path, control: Path, sid: str):
    with control_lock(control), snapshot_lease(control, sid):
        directory = snapshot_directory(root, sid)
        proof = validate_snapshot_directory(directory)
        records = registry(control)
        previous = records["snapshots"].get(sid, {})
        records["snapshots"][sid] = {
            "state": "active" if active_id(control) == sid else "validated",
            "manifest_sha256": proof["manifest_sha256"], "validated_at": utc_now(),
        }
        if previous.get("state") == "retired":
            records["snapshots"][sid]["state"] = "retired"
        atomic_json(control / "snapshots_registry.json", records)
    return {"snapshot_id": sid, "valid": True, "counts": proof["manifest"]["counts"]}


def request_activation(root: Path, control: Path, sid: str, *, rollback=False, timeout=60):
    with control_lock(control), snapshot_lease(control, sid):
        directory = snapshot_directory(root, sid)
        if pending_request(control):
            raise ValueError("Có yêu cầu chuyển snapshot chưa được xác nhận; kiểm tra activation_result.json và active.json")
        records = registry(control)
        record = records["snapshots"].get(sid, {})
        if record.get("state") not in {"validated", "active", "retired"}:
            raise ValueError("Chạy validate thành công trước khi kích hoạt hoặc rollback")
        proof = validate_snapshot_directory(directory)
        if proof["manifest_sha256"] != record.get("manifest_sha256"):
            raise ValueError("Snapshot thay đổi sau validate; cần kiểm định lại")
        operation = uuid4().hex
        atomic_json(control / "activation_request.json", {
            "operation_id": operation, "snapshot_id": sid,
            "manifest_sha256": proof["manifest_sha256"],
            "expected_active": active_id(control), "rollback": rollback, "requested_at": utc_now(),
        })
    deadline = monotonic() + timeout
    while True:
        result = read_json(control / "activation_result.json", {})
        if result.get("operation_id") == operation:
            if result.get("status") != "ok":
                raise ValueError(result.get("message", "API không chấp nhận snapshot"))
            pointer = read_json(control / "active.json", {})
            if pointer.get("operation_id") != operation or active_id(control) != sid:
                raise ValueError("Kết quả kích hoạt không còn khớp active.json; kiểm tra trạng thái trước khi thử lại")
            return {"active_snapshot_id": sid, "operation_id": operation}
        if monotonic() >= deadline:
            raise TimeoutError(
                f"Chưa được API xác nhận operation_id={operation}; kiểm tra activation_result.json và active.json trước khi thử lại"
            )
        sleep(min(0.05, max(0, deadline - monotonic())))


def remove_snapshot(root: Path, control: Path, sid: str):
    with control_lock(control), snapshot_lease(control, sid, exclusive=True, timeout=0):
        directory = snapshot_directory(root, sid)
        if active_id(control) == sid:
            raise ValueError(f"Không được xóa snapshot đang active: {sid}")
        request = pending_request(control)
        if request and request.get("snapshot_id") == sid:
            raise ValueError("Không được xóa snapshot đang chờ kích hoạt")
        records = registry(control)
        # rmtree does not follow descendant symlinks; the root must be a real
        # immediate child, and the exclusive lease blocks API readers/loaders.
        shutil.rmtree(directory)
        records["snapshots"].pop(sid, None)
        atomic_json(control / "snapshots_registry.json", records)
    return {"removed": sid}
