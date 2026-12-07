"""Snapshot lifecycle regressions, using authored data and synthetic vectors."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import json
import sqlite3
import subprocess
import sys
from threading import Event
from uuid import uuid4

from click.testing import CliRunner
from fastapi.testclient import TestClient
import faiss
import numpy as np
import pytest

from catalog_fixture import create_snapshot
from ai_library import cli
from ai_library.book_embeddings import book_text
from ai_library.snapshot_control import active_id, atomic_json, read_json
from ai_library.snapshot_operations import remove_snapshot, request_activation, validate_snapshot
from ai_library.snapshot_validation import validate_snapshot_directory
from src.config import settings
from src.main import app
from src.services.catalog import CatalogError, CatalogHandle, dataset_hash, open_catalog
from src.services.snapshot import snapshot_service
from src.services import snapshot_activation


@pytest.fixture
def store(tmp_path, monkeypatch):
    first = create_snapshot(tmp_path, "v1")
    second = create_snapshot(tmp_path, "v2", text_suffix=" Phiên bản mới.", activate=False)
    root, control = first["snapshot_root"], first["control_root"]
    monkeypatch.setattr(cli, "SNAPSHOT_ROOT", root)
    monkeypatch.setattr(cli, "CONTROL_ROOT", control)
    monkeypatch.setattr(settings, "SNAPSHOT_ROOT", str(root))
    monkeypatch.setattr(settings, "CONTROL_ROOT", str(control))
    monkeypatch.setattr(settings, "SMARTLIBAI_DEMO_SNAPSHOT", None)
    monkeypatch.setattr(settings, "CLASSROOM_DEMO_SNAPSHOT", None)
    monkeypatch.setattr(settings, "SMARTLIBAI_LOCAL_CORE", False)
    return root, control, first, second


def invoke(*arguments):
    result = CliRunner().invoke(cli.main, arguments)
    return result, json.loads(result.output)


def submit(control, sid="v2", *, expected="v1"):
    record = read_json(control / "snapshots_registry.json")["snapshots"][sid]
    request = dict(operation_id=uuid4().hex, snapshot_id=sid, expected_active=expected,
                   manifest_sha256=record["manifest_sha256"], rollback=False)
    atomic_json(control / "activation_request.json", request)
    return request


@pytest.mark.parametrize("damage", ["empty", "hash", "offset"])
def test_validate_rejects_bad_snapshots_and_preserves_active(store, damage):
    root, control, _, second = store
    directory = second["snapshot_dir"]
    if damage == "empty":
        for path in directory.iterdir():
            path.unlink()
    elif damage == "hash":
        with (directory / "catalog.sqlite").open("ab") as stream:
            stream.write(b"tampered")
    else:
        from catalog_fixture import refresh_manifest
        with closing(sqlite3.connect(directory / "catalog.sqlite")) as db, db:
            db.execute("UPDATE paragraphs SET char_start=char_start+1")
        refresh_manifest(directory)
    before = (control / "active.json").read_bytes()
    result, payload = invoke("validate", "--snapshot", "v2")
    assert result.exit_code == 1 and payload["status"] == "error"
    assert (control / "active.json").read_bytes() == before
    assert not (control / "snapshots_registry.json").exists()


def test_validate_registers_actual_manifest_and_counts(store):
    root, control, _, second = store
    result, payload = invoke("validate", "--snapshot", "v2")
    assert result.exit_code == 0 and payload["data"]["valid"] is True
    assert payload["data"]["counts"]["book_count"] == 2
    entry = read_json(control / "snapshots_registry.json")["snapshots"]["v2"]
    assert entry["state"] == "validated"
    assert entry["manifest_sha256"] == hashlib.sha256((second["snapshot_dir"] / "manifest.json").read_bytes()).hexdigest()


@pytest.mark.parametrize("command", ["activate", "rollback"])
@pytest.mark.parametrize("sid", ["missing", "v2", "../outside"])
def test_switch_refuses_missing_unvalidated_or_unsafe_targets(store, command, sid):
    _, control, _, _ = store
    before = (control / "active.json").read_bytes()
    result, payload = invoke(command, "--snapshot", sid, "--timeout", ".1")
    assert result.exit_code == 1 and payload["status"] == "error"
    assert (control / "active.json").read_bytes() == before
    assert not (control / "activation_request.json").exists()


def test_api_acknowledges_activation_and_rollback_while_old_reader_finishes(store, monkeypatch):
    root, control, _, _ = store
    validate_snapshot(root, control, "v1")
    validate_snapshot(root, control, "v2")
    validations = []
    validate = CatalogHandle.validate

    def record_validation(handle, **kwargs):
        validations.append(handle.snapshot_id)
        return validate(handle, **kwargs)

    monkeypatch.setattr(CatalogHandle, "validate", record_validation)
    with TestClient(app) as client, snapshot_service.open_catalog("v1") as old:
        result, payload = invoke("activate", "--snapshot", "v2", "--timeout", "5")
        assert result.exit_code == 0, result.output
        pointer = read_json(control / "active.json")
        assert pointer["active_snapshot_id"] == "v2" and pointer["activated_at"].endswith("Z")
        assert pointer["operation_id"] == payload["data"]["operation_id"]
        assert old.snapshot_id == "v1" and old.rows("SELECT snapshot_id FROM books")[0][0] == "v1"
        # The CLI and API preflight independently. Serving reuses the API proof.
        assert validations.count("v2") == 2
        assert client.get("/api/v1/health").json()["catalog_ready"] is True
        assert client.get("/api/v1/books").json()["snapshot_id"] == "v2"
        assert validations.count("v2") == 2
        result, _ = invoke("rollback", "--snapshot", "v1", "--timeout", "5")
        assert result.exit_code == 0, result.output
    records = read_json(control / "snapshots_registry.json")["snapshots"]
    assert records["v1"]["state"] == "active" and records["v2"]["state"] == "retired"
    assert read_json(control / "active.json")["rollback"] is True


def test_api_rejects_stale_expected_active(store):
    root, control, _, _ = store
    validate_snapshot(root, control, "v2")
    request = submit(control, expected="other")
    snapshot_activation.process_activation_request()
    assert active_id(control) == "v1"
    result = read_json(control / "activation_result.json")
    assert result["operation_id"] == request["operation_id"] and result["status"] == "error"


def test_changed_manifest_cannot_be_activated_after_validate(store):
    root, control, _, second = store
    validate_snapshot(root, control, "v2")
    path = second["snapshot_dir"] / "manifest.json"
    path.write_bytes(path.read_bytes() + b" ")
    result, _ = invoke("activate", "--snapshot", "v2", "--timeout", ".1")
    assert result.exit_code == 1 and active_id(control) == "v1"
    assert not (control / "activation_request.json").exists()


def test_failed_api_preflight_keeps_old_pointer(store, monkeypatch):
    root, control, _, _ = store
    validate_snapshot(root, control, "v2")
    submit(control)
    before = (control / "active.json").read_bytes()
    def fail(*args, **kwargs):
        raise ValueError("simulated load failure")
    monkeypatch.setattr(snapshot_activation, "validate_snapshot_directory", fail)
    snapshot_activation.process_activation_request()
    assert (control / "active.json").read_bytes() == before
    assert read_json(control / "activation_result.json")["status"] == "error"


def test_api_recovers_ack_after_pointer_was_already_swapped(store):
    root, control, _, _ = store
    validate_snapshot(root, control, "v2")
    request = submit(control)
    atomic_json(control / "active.json", {"active_snapshot_id": "v2", "operation_id": request["operation_id"]})
    snapshot_activation.process_activation_request()
    result = read_json(control / "activation_result.json")
    assert result["status"] == "ok" and result["operation_id"] == request["operation_id"]
    assert read_json(control / "snapshots_registry.json")["snapshots"]["v2"]["state"] == "active"


def test_registry_write_failure_after_commit_does_not_report_false_activation_failure(store, monkeypatch):
    root, control, _, _ = store
    validate_snapshot(root, control, "v2")
    submit(control)
    original = snapshot_activation.atomic_json
    def fail_registry(path, value):
        if path.name == "snapshots_registry.json":
            raise OSError("authored registry disk failure")
        original(path, value)
    monkeypatch.setattr(snapshot_activation, "atomic_json", fail_registry)
    snapshot_activation.process_activation_request()
    assert active_id(control) == "v2"
    assert read_json(control / "activation_result.json")["status"] == "ok"
    result, payload = invoke("list-snapshots")
    assert result.exit_code == 0 and payload["data"]["states"]["v2"] == "active"


def test_cli_timeout_does_not_claim_success_or_cancel_pending_request(store):
    root, control, _, _ = store
    validate_snapshot(root, control, "v2")
    result, payload = invoke("activate", "--snapshot", "v2", "--timeout", ".1")
    assert result.exit_code == 1 and payload["status"] == "error" and active_id(control) == "v1"
    with pytest.raises(ValueError, match="chưa được xác nhận"):
        request_activation(root, control, "v2", timeout=.1)
    snapshot_activation.process_activation_request()
    assert active_id(control) == "v2"


@pytest.mark.parametrize("guard", ["active", "legacy_active", "pending", "malformed_control", "symlink", "reader"])
def test_remove_refuses_active_loading_or_unsafe_snapshot(store, guard):
    root, control, _, second = store
    sid = "v1" if guard in {"active", "legacy_active"} else "v2"
    if guard == "legacy_active":
        atomic_json(control / "active.json", {"active_snapshot_id": None, "snapshot_id": "v1"})
    elif guard == "pending":
        validate_snapshot(root, control, sid)
        submit(control)
    elif guard == "malformed_control":
        (control / "active.json").write_text("not JSON")
    elif guard == "symlink":
        sid = "alias"
        try:
            (root / sid).symlink_to(second["snapshot_dir"], target_is_directory=True)
        except OSError as error:
            if sys.platform == "win32" and error.winerror == 1314:
                pytest.skip("Windows session lacks permission to create symlinks")
            raise
    if guard == "reader":
        with snapshot_service.open_catalog(sid), ThreadPoolExecutor() as pool:
            failure = pool.submit(remove_snapshot, root, control, sid)
            with pytest.raises(TimeoutError):
                failure.result(timeout=3)
    else:
        result, payload = invoke("remove", "--snapshot", sid, "--confirm-snapshot", sid)
        assert result.exit_code == 1 and payload["status"] == "error"
    assert (root / sid).exists()


def test_remove_uses_real_cross_process_lock(store):
    root, control, _, _ = store
    code = """
from pathlib import Path
import sys
from ai_library.snapshot_control import snapshot_lease
with snapshot_lease(Path(sys.argv[1]), 'v2'):
    print('ready', flush=True)
    sys.stdin.readline()
"""
    child = subprocess.Popen([sys.executable, "-c", code, str(control)], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        assert child.stdout.readline().strip() == "ready"
        with pytest.raises(TimeoutError):
            remove_snapshot(root, control, "v2")
    finally:
        child.communicate("\n", timeout=5)
    assert child.returncode == 0


def test_remove_deletes_files_and_registry_only_after_confirmation(store):
    root, control, _, _ = store
    validate_snapshot(root, control, "v2")
    result, _ = invoke("remove", "--snapshot", "v2", "--confirm-snapshot", "wrong")
    assert result.exit_code == 2 and (root / "v2").exists()
    result, payload = invoke("remove", "--snapshot", "v2", "--confirm-snapshot", "v2")
    assert result.exit_code == 0 and payload["data"]["removed"] == "v2"
    assert not (root / "v2").exists() and (root / "v1").exists()
    assert "v2" not in read_json(control / "snapshots_registry.json")["snapshots"]


def test_list_reconciles_registry_states_against_active_pointer(store):
    root, control, _, _ = store
    validate_snapshot(root, control, "v1")
    validate_snapshot(root, control, "v2")
    atomic_json(control / "active.json", {"active_snapshot_id": "v2"})
    result, payload = invoke("list-snapshots")
    assert result.exit_code == 0
    assert payload["data"]["states"] == {"v1": "retired", "v2": "active"}


def add_synthetic_vectors(directory):
    """Complete the authored Reader fixture with real FAISS, no model claim."""
    manifest = json.loads((directory / "manifest.json").read_bytes())
    with open_catalog(directory, directory.name) as handle:
        labels = {kind: {} for kind in ("genre", "topic")}
        for row in handle.rows("SELECT kind,code,label FROM taxonomy"):
            labels[row["kind"]][row["code"]] = row["label"]
        mapping = []
        from types import SimpleNamespace
        for position, book in enumerate(handle.rows("SELECT * FROM books ORDER BY book_id")):
            summary = handle.summary(book)
            topics = [row[0] for row in handle.rows(
                "SELECT code FROM book_labels WHERE book_id=? AND kind='topic' ORDER BY code", (book["book_id"],),
            )]
            text = book_text(SimpleNamespace(**summary, topics=topics), labels["genre"], labels["topic"])
            mapping.append(dict(snapshot_id=directory.name, index_name="books", row_id=position,
                                object_id=book["book_id"], content_hash=hashlib.sha256(text.encode()).hexdigest()))
    vectors = np.eye(len(mapping), 384, dtype=np.float32)
    index = faiss.IndexFlatIP(384)
    index.add(vectors)
    faiss.write_index(index, str(directory / "books.faiss"))
    (directory / "mapping.jsonl").write_text("".join(json.dumps(row)+"\n" for row in mapping))
    with closing(sqlite3.connect(directory / "catalog.sqlite")) as db, db:
        db.executemany("INSERT INTO vector_mapping VALUES (:snapshot_id,:index_name,:row_id,:object_id,:content_hash)", mapping)
    manifest["counts"]["vector_count"]["books"] = len(mapping)
    manifest["thresholds"]["search"] = .5
    refresh_artifacts(directory, manifest)


def refresh_artifacts(directory, manifest):
    manifest["files"] = [dict(path=name, sha256=hashlib.sha256((directory/name).read_bytes()).hexdigest(),
                               size_bytes=(directory/name).stat().st_size)
                         for name in ("catalog.sqlite", "books.faiss", "mapping.jsonl")]
    manifest["dataset_hash"] = dataset_hash(manifest["files"])
    (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


@pytest.mark.parametrize("damage", [None, "wrong_dimension", "mapping", "content_hash"])
def test_validator_checks_real_faiss_and_mapping_even_with_matching_file_hashes(store, damage):
    root, control, _, second = store
    directory = second["snapshot_dir"]
    add_synthetic_vectors(directory)
    manifest = json.loads((directory / "manifest.json").read_bytes())
    if damage == "wrong_dimension":
        index = faiss.IndexFlatIP(8)
        index.add(np.eye(2, 8, dtype=np.float32))
        faiss.write_index(index, str(directory / "books.faiss"))
    elif damage == "mapping":
        (directory / "mapping.jsonl").write_text("{}\n")
    elif damage == "content_hash":
        rows = [json.loads(line) for line in (directory / "mapping.jsonl").read_bytes().splitlines()]
        rows[0]["content_hash"] = "0" * 64
        (directory / "mapping.jsonl").write_text("".join(json.dumps(row)+"\n" for row in rows))
        with closing(sqlite3.connect(directory / "catalog.sqlite")) as db, db:
            db.execute("UPDATE vector_mapping SET content_hash=? WHERE row_id=0", ("0"*64,))
    refresh_artifacts(directory, manifest)
    if damage is None:
        assert validate_snapshot_directory(directory)["manifest"]["counts"]["vector_count"]["books"] == 2
    else:
        with pytest.raises((ValueError, KeyError, CatalogError)):
            validate_snapshot_directory(directory)


def test_api_warms_encoder_before_accepting_vector_snapshot(store, monkeypatch):
    root, control, _, second = store
    add_synthetic_vectors(second["snapshot_dir"])
    validate_snapshot(root, control, "v2")
    from src.services.search import search_service
    called = Event()
    def unavailable(config):
        called.set()
        raise RuntimeError("authored missing encoder scenario")
    monkeypatch.setattr(search_service, "get_encoder", unavailable)
    submit(control)
    snapshot_activation.process_activation_request()
    assert called.is_set() and active_id(control) == "v1"
    assert read_json(control / "activation_result.json")["status"] == "error"
    monkeypatch.setattr(search_service, "get_encoder", lambda config: object())
    submit(control)
    snapshot_activation.process_activation_request()
    assert active_id(control) == "v2" and read_json(control / "activation_result.json")["status"] == "ok"
