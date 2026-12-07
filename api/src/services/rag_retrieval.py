"""Retrieve evidence from the chunk index of one edition in a pinned catalog."""

from dataclasses import dataclass
import hashlib
from pathlib import Path
from sqlite3 import Row

import faiss
import numpy as np

from ai_library.e5_encoder import DIMENSION, embedding_config, validate_vectors
from src.services.catalog import CatalogHandle


@dataclass(frozen=True)
class ChunkHit:
    row_id: int
    score: float
    chunk: Row


def load_chunk_index(catalog: CatalogHandle, directory: Path, book_id: str):
    book = catalog.book(book_id)
    if not book["has_fulltext"]:
        raise ValueError("Ấn bản chưa có toàn văn")
    index_name = f"chunks:{book_id}"
    count = catalog.manifest["counts"]["vector_count"].get(index_name, 0)
    if not count or catalog.manifest["embedding"] != embedding_config():
        raise ValueError("Chưa có chỉ mục đoạn với cấu hình E5 phù hợp")
    name = f"chunks/{book_id}.faiss"
    entry = next((item for item in catalog.manifest["files"] if item["path"] == name), None)
    if entry is None:
        raise ValueError("Manifest thiếu chỉ mục đoạn của ấn bản")
    payload = (directory / name).read_bytes()
    if len(payload) != entry["size_bytes"] or hashlib.sha256(payload).hexdigest() != entry["sha256"]:
        raise ValueError("Chỉ mục đoạn không khớp hash hoặc kích thước trong manifest")
    index = faiss.deserialize_index(np.frombuffer(payload, dtype=np.uint8))
    if not isinstance(index, faiss.IndexFlatIP) or index.d != DIMENSION or index.ntotal != count:
        raise ValueError("Chỉ mục đoạn không khớp cấu hình hoặc số vector")
    return index


def rank_chunks(catalog: CatalogHandle, directory: Path, book_id: str, query: np.ndarray, *,
                chapter_id: str | None = None) -> list[ChunkHit]:
    """Return at most eight results by descending score and ascending row ID."""
    index_name = f"chunks:{book_id}"
    index = load_chunk_index(catalog, directory, book_id)
    validate_vectors(query, 1)
    allowed_rows = None
    if chapter_id is not None:
        allowed_rows = {row[0] for row in catalog.rows(
            "SELECT m.row_id FROM vector_mapping m JOIN chunks c "
            "ON c.snapshot_id=m.snapshot_id AND c.chunk_id=m.object_id AND c.content_hash=m.content_hash "
            "WHERE m.snapshot_id=? AND m.index_name=? AND c.book_id=? AND c.chapter_id=?",
            (catalog.snapshot_id, index_name, book_id, chapter_id),
        )}
    # FlatIP scores every row in any event. Sorting the scores also resolves
    # ties at the boundary of the top eight within the requested scope.
    scores, row_ids = index.search(query, index.ntotal)
    eligible = (hit for hit in zip(scores[0], row_ids[0]) if allowed_rows is None or hit[1] in allowed_rows)
    ranked = sorted(eligible, key=lambda hit: (-hit[0], hit[1]))[:8]
    hits = []
    for score, row_id in ranked:
        rows = catalog.rows(
            "SELECT c.* FROM vector_mapping m JOIN chunks c "
            "ON c.snapshot_id=m.snapshot_id AND c.chunk_id=m.object_id AND c.content_hash=m.content_hash "
            "WHERE m.snapshot_id=? AND m.index_name=? AND m.row_id=? AND c.book_id=?",
            (catalog.snapshot_id, index_name, int(row_id), book_id),
        )
        if len(rows) != 1:
            raise ValueError("Hàng chỉ mục không ánh xạ tới chunk của ấn bản")
        hits.append(ChunkHit(int(row_id), float(score), rows[0]))
    return hits


def select_chunks(hits: list[ChunkHit]) -> list[ChunkHit]:
    """Keep up to four hits in rank order, deduplicating by content hash."""
    selected = []
    seen = set()
    for hit in hits:
        digest = hit.chunk["content_hash"]
        if digest not in seen:
            selected.append(hit)
            seen.add(digest)
            if len(selected) == 4:
                break
    return selected


def chapter_overview(catalog: CatalogHandle, directory: Path, book_id: str, chapter_id: str) -> tuple[list[Row], int]:
    """Sample a chapter in reading order, keeping both ends when possible."""
    load_chunk_index(catalog, directory, book_id)
    rows = catalog.rows(
        "SELECT * FROM chunks WHERE snapshot_id=? AND book_id=? AND chapter_id=? "
        "ORDER BY char_start, chunk_id COLLATE BINARY",
        (catalog.snapshot_id, book_id, chapter_id),
    )
    unique = {}
    for row in rows:
        unique.setdefault(row["content_hash"], row)
    chunks = list(unique.values())
    size = len(chunks)
    return (chunks if size <= 4 else [chunks[(size - 1) * index // 3] for index in range(4)]), size
