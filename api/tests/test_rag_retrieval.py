import hashlib
from types import SimpleNamespace

import faiss
import numpy as np
import pytest

from ai_library.e5_encoder import DIMENSION, embedding_config
from src.services.rag_retrieval import rank_chunks, select_chunks


def test_rank_and_select_only_from_requested_edition(tmp_path):
    query = np.eye(1, DIMENSION, dtype=np.float32)
    index = faiss.IndexFlatIP(DIMENSION)
    vectors = np.zeros((10, DIMENSION), dtype=np.float32)
    vectors[:, 0] = [1, 1, 0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.4, 0.3]
    vectors[:, 1] = np.sqrt(1 - vectors[:, 0] ** 2)
    index.add(vectors)
    index_dir = tmp_path / "chunks"
    index_dir.mkdir()
    path = index_dir / "edition.faiss"
    faiss.write_index(index, str(path))
    content = path.read_bytes()
    manifest = {
        "embedding": embedding_config(),
        "counts": {"vector_count": {"chunks:edition": 10, "chunks:other": 200}},
        "files": [{
            "path": "chunks/edition.faiss", "size_bytes": len(content),
            "sha256": hashlib.sha256(content).hexdigest(),
        }],
    }

    def book(book_id):
        assert book_id in {"edition", "other"}
        return {"has_fulltext": True}

    def rows(_sql, params):
        sid, name, row_id, book_id = params
        assert (sid, name, book_id) == ("snapshot", "chunks:edition", "edition")
        return [{"book_id": book_id, "content_hash": str(0 if row_id < 2 else row_id)}]

    catalog = SimpleNamespace(snapshot_id="snapshot", manifest=manifest, book=book, rows=rows)
    hits = rank_chunks(catalog, tmp_path, "edition", query)
    assert [hit.row_id for hit in hits] == list(range(8))
    assert [hit.row_id for hit in select_chunks(hits)] == [0, 2, 3, 4]
    assert all(hit.chunk["book_id"] == "edition" for hit in hits)
    with pytest.raises(ValueError, match="Manifest"):
        rank_chunks(catalog, tmp_path, "other", query)
    path.write_bytes(content[:-1] + bytes([content[-1] ^ 1]))
    with pytest.raises(ValueError, match="hash"):
        rank_chunks(catalog, tmp_path, "edition", query)
