"""Single API worker accepts operator requests through the shared control volume."""

import asyncio
import logging
import re
from time import monotonic

from ai_library.snapshot_control import (
    active_id, atomic_json, control_lock, pending_request, read_json, registry,
    snapshot_directory, snapshot_lease, utc_now,
)
from ai_library.snapshot_validation import validate_snapshot_directory
from src.config import settings
from src.services.snapshot import snapshot_service

logger = logging.getLogger("smartlib.activation")


def process_activation_request():
    control = settings.control_path
    if settings.demo_snapshot is not None or not (control / "activation_request.json").exists():
        return
    with control_lock(control):
        request = pending_request(control)
        if request is None:
            return
        operation = request.get("operation_id")
        if not isinstance(operation, str) or not re.fullmatch(r"[0-9a-f]{32}", operation):
            raise ValueError("operation_id không hợp lệ")
        sid = request.get("snapshot_id")
        try:
            with snapshot_lease(control, sid):
                directory = snapshot_directory(settings.snapshot_path, sid)
                pointer = read_json(control / "active.json", {})
                recovering = pointer.get("operation_id") == operation and active_id(control) == sid
                if not recovering and active_id(control) != request.get("expected_active"):
                    raise ValueError("Snapshot active đã đổi sau khi gửi yêu cầu; kiểm tra trạng thái trước khi thử lại")
                records = registry(control)
                record = records["snapshots"].get(sid, {})
                if record.get("state") not in {"validated", "active", "retired"}:
                    raise ValueError("Snapshot chưa được validate")
                deadline = monotonic() + 60
                proof = validate_snapshot_directory(
                    directory, allow_local_core=settings.local_core_enabled,
                    catalog_validation=snapshot_service.catalog_validation,
                )
                if proof["manifest_sha256"] != request.get("manifest_sha256") or proof["manifest_sha256"] != record.get("manifest_sha256"):
                    raise ValueError("Snapshot đã thay đổi sau validate")
                if proof["manifest"]["counts"]["vector_count"].get("books", 0):
                    from src.services.search import load_snapshot, search_service
                    from src.services.recommendation_snapshot import load_recommendation_snapshot

                    snapshot = load_snapshot(sid, deadline)
                    search_service.get_encoder(snapshot.embedding)
                    load_recommendation_snapshot(sid, deadline=deadline)
                if monotonic() >= deadline:
                    raise TimeoutError("Quá thời gian nạp thử snapshot")
                if not recovering:
                    if active_id(control) != request.get("expected_active"):
                        raise ValueError("Snapshot active đã đổi trong khi nạp thử")
                    atomic_json(control / "active.json", {
                        "active_snapshot_id": sid, "activated_at": utc_now(),
                        "operation_id": operation, "manifest_sha256": proof["manifest_sha256"],
                        "rollback": request.get("rollback") is True,
                    })
                # active.json is authoritative, including restart recovery if a
                # process stopped after the atomic pointer swap but before ACK.
                for key, entry in records["snapshots"].items():
                    if key == sid:
                        entry["state"] = "active"
                    elif entry.get("state") == "active":
                        entry["state"] = "retired"
                try:
                    atomic_json(control / "snapshots_registry.json", records)
                except OSError:
                    # The pointer has committed. A stale secondary registry must
                    # not turn that success into a false failure; reads reconcile
                    # its states against active.json, also after a crash.
                    logger.exception("Không cập nhật được registry sau kích hoạt %s", operation)
                result = {"operation_id": operation, "status": "ok", "active_snapshot_id": sid}
        except Exception:
            logger.exception("Không chấp nhận yêu cầu kích hoạt %s", operation)
            result = {
                "operation_id": operation, "status": "error", "snapshot_id": sid,
                "message": "API không nạp được snapshot hoặc trạng thái active đã đổi; xem log API và kiểm định lại",
            }
        atomic_json(control / "activation_result.json", {**result, "completed_at": utc_now()})


async def watch_activation_requests(stop: asyncio.Event):
    while not stop.is_set():
        try:
            await asyncio.to_thread(process_activation_request)
        except Exception:
            logger.exception("Không đọc được yêu cầu điều khiển snapshot")
        try:
            await asyncio.wait_for(stop.wait(), timeout=1)
        except TimeoutError:
            pass
