"""Offline snapshot checks, using the same catalog rules as the serving API."""

from collections import defaultdict
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import faiss
import numpy as np

from ai_library.book_embeddings import book_text
from ai_library.e5_encoder import embedding_config, validate_vectors
from ai_library.snapshot_control import ID


def validate_snapshot_directory(directory: Path, *, allow_local_core=True, catalog_validation=None):
    # Editable CLI installs run from the repository; packaged Docker installs
    # expose /app/api on PYTHONPATH, alongside the shared pipeline package.
    try:
        from src.services.catalog import open_catalog
    except ModuleNotFoundError as error:
        if error.name not in {"src", "src.services", "src.services.catalog"}:
            raise
        api = Path(__file__).resolve().parents[2] / "api"
        if not api.is_dir():
            raise RuntimeError("Cần module catalog API để kiểm định snapshot") from error
        sys.path.insert(0, str(api))
        from src.services.catalog import open_catalog

    directory = directory.absolute()
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("Không tìm thấy thư mục snapshot an toàn")
    before = (directory / "manifest.json").read_bytes()
    with open_catalog(directory, directory.name, allow_local_core=allow_local_core,
                      validation_cache=catalog_validation) as handle:
        manifest = handle.manifest
        files = {entry["path"]: entry for entry in manifest["files"]}
        fingerprints = {}
        for name, entry in files.items():
            path = directory / name
            data = path.read_bytes()
            checksum = hashlib.sha256(data).hexdigest()
            if checksum != entry["sha256"] or len(data) != entry["size_bytes"]:
                raise ValueError(f"Hash hoặc kích thước không khớp: {name}")
            fingerprints[name] = checksum
        mapping = [dict(row) for row in handle.rows("SELECT * FROM vector_mapping ORDER BY index_name,row_id")]
        if mapping or "mapping.jsonl" in files:
            if "mapping.jsonl" not in files:
                raise ValueError("Thiếu mapping.jsonl")
            rows = [json.loads(line) for line in (directory / "mapping.jsonl").read_bytes().splitlines()]
            if sorted(rows, key=lambda row: (row["index_name"], row["row_id"])) != mapping:
                raise ValueError("Mapping JSONL không khớp SQLite")
        by_index = defaultdict(list)
        for row in mapping:
            by_index[row["index_name"]].append(row)
        expected_indices = set()
        for name, count in manifest["counts"]["vector_count"].items():
            if name != "books" and (not name.startswith("chunks:") or not ID.fullmatch(name[7:])):
                raise ValueError("Tên chỉ mục không hợp lệ")
            artifact = "books.faiss" if name == "books" else f"chunks/{name[7:]}.faiss"
            if not count and artifact not in files:
                continue
            if artifact not in files:
                raise ValueError(f"Thiếu chỉ mục: {artifact}")
            expected_indices.add(artifact)
            if manifest["embedding"] != embedding_config():
                raise ValueError("Cấu hình embedding không đúng revision E5")
            index = faiss.read_index(str(directory / artifact))
            if not isinstance(index, faiss.IndexFlatIP) or index.d != 384 or index.ntotal != count:
                raise ValueError(f"Sai loại, chiều hoặc số vector: {artifact}")
            validate_vectors(index.reconstruct_n(0, count), count)
        if {name for name in files if name.endswith(".faiss")} != expected_indices:
            raise ValueError("Chỉ mục không được khai báo trong counts")
        labels = {kind: {} for kind in ("genre", "topic")}
        for row in handle.rows("SELECT kind,code,label FROM taxonomy"):
            labels[row["kind"]][row["code"]] = row["label"]
        for row in by_index["books"]:
            book = handle.book(row["object_id"])
            summary = handle.summary(book)
            topics = [label[0] for label in handle.rows(
                "SELECT code FROM book_labels WHERE snapshot_id=? AND book_id=? AND kind='topic' ORDER BY code",
                (handle.snapshot_id, book["book_id"]),
            )]
            text = book_text(SimpleNamespace(**{**summary, "topics": topics}), labels["genre"], labels["topic"])
            if hashlib.sha256(text.encode()).hexdigest() != row["content_hash"]:
                raise ValueError("Vector mapping không khớp nội dung sách")
    if before != (directory / "manifest.json").read_bytes() or any(
        hashlib.sha256((directory / name).read_bytes()).hexdigest() != checksum
        for name, checksum in fingerprints.items()
    ):
        raise ValueError("Snapshot thay đổi trong khi kiểm định")
    return {"manifest": manifest, "manifest_sha256": hashlib.sha256(before).hexdigest()}
