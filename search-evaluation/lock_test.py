"""Freeze the DEV-selected evaluation setup before TEST ranking."""
from datetime import datetime, timezone
from pathlib import Path
from hashlib import sha256
import json

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "local-output/test-001"

def digest(path):
    return sha256(path.read_bytes()).hexdigest()

def main():
    grid = ROOT / "local-output/dev-001/dev_rrf_grid.json"
    query = ROOT / "queries_test_v2.tsv"
    snapshot = Path("D:/UET.CS2046_6-G16-SmartLibAI/data/snapshots/local-rag-scope10-rc1/manifest.json")
    labels = ROOT / "local-output/dev-001/dev_final_labels.json"
    doc = json.loads(grid.read_text(encoding="utf-8"))
    winner = doc["best"] if "best" in doc else doc["winner"]
    assert winner["e5_weight"] == .5 and winner["bm25_weight"] == .5
    assert winner["constant"] == 60 and winner["candidate_depth"] == 20
    assert digest(query) == "0af1990dbc7148477fe17e22eb6ba8a2510ab66fd9224298b5a709791592b5b8"
    assert digest(snapshot) == "28388dc76381eb60c1c41ec7c6b1adc95df7bdf8e6127418982b31fdeb82c4ba"
    assert digest(labels) == "c250fe4e8f90ab15b80982d1c99b0fd5eb87aab2824458eb4e0101d40bd05e94"
    OUT.mkdir(parents=True, exist_ok=True)
    dest = OUT / "test_lock.json"
    if dest.exists():
        raise FileExistsError(dest)
    lock = {
        "locked_at_utc": datetime.now(timezone.utc).isoformat(),
        "selected_candidate": "weighted_rrf",
        "fallback": "e5_faiss",
        "methods": ["bm25", "e5", "rrf"],
        "rrf": {"e5_weight": .5, "bm25_weight": .5, "constant": 60, "candidate_depth": 20},
        "snapshot_id": "local-rag-scope10-rc1",
        "snapshot_manifest_sha256": digest(snapshot),
        "query_dataset_sha256": digest(query),
        "dev_labels_sha256": digest(labels),
        "dev_grid_sha256": digest(grid),
        "tie_break": "book_id ascending",
        "metrics": "macro nDCG@10 (gain 2^label-1, ideal over judged pool, zero if no relevant) and binary Precision@5 (label>0)",
        "weak_match": "E5 cosine threshold only; no raw RRF-score threshold",
        "test_labels_status": "unseen at lock",
    }
    dest.write_text(json.dumps(lock, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(dest, digest(dest))

if __name__ == "__main__":
    main()
