# RAG evaluation

Dataset 30 câu và protocol đã được **USER_APPROVED**. SHA-256 dataset: `f8dfff2c88a02729fddd49997be80a49b5203a2a4ef9af907ec93d6c2808dba4`. `rag_eval_approval.json` khóa thêm SHA-256 protocol. Không sửa hai artifact đã duyệt.

Đã chạy E5/FAISS offline: `rag_eval_dev_results.jsonl` (12 câu), `rag_threshold_sweep.csv`, `rag_threshold_lock.json` và `rag_eval_test_results.jsonl` (18 câu). Threshold được chọn theo protocol: `-1.0`. `report_rag_eval.md` có bảng từng câu và metrics hiện có.

Stack thử nghiệm riêng ở `stack/` là bản sao RC1, manifest đã khóa ngưỡng và checksum; RC1 gốc không đổi. API 8013 health-ready. Live dev/test đã hoàn tất và lưu trong `rag_eval_dev_live.jsonl`, `rag_eval_test_live.jsonl`; metrics được tính lại từ các kết quả đã lưu trong `rag_eval_metrics.json`. Người dùng xác nhận đồng ý với 6/6 đối chiếu dẫn chứng có hỗ trợ AI ngày 04-12-2026 trong `rag_eval_review.csv`. Xác nhận này không phải đánh giá độc lập hoặc biên bản nghiệm thu; answer correctness và semantic citation correctness chưa được chấm riêng.

Đã dùng `.venv` native và Gemini Developer API theo xác nhận của người dùng. Runner cache/resume từng phản hồi. Không chạy lại retrieval hoặc sweep, không chỉnh dataset/ngưỡng theo test. Ba gate định lượng trên bộ test hiện tại đạt: citation 3/3, claim support 6/6, correct refusal 6/6. False refusal 3/6 và giới hạn retrieval/context đã được chấp nhận cho BTL hiện tại. Evaluation đóng tại cấu hình `-1.0`.

Repository công khai chỉ nhận bản dẫn xuất không chứa trích đoạn toàn văn: `rag_eval_public_cases.jsonl` (30 ID/nhãn/locator/hash), `rag_eval_public_live.jsonl` (30 status và cấu trúc citation), `rag_eval_public_review.csv` (6 xác nhận của người dùng), SHA dataset gốc, approval, protocol, retrieval IDs/scores, sweep, threshold lock, metrics và report. `data/reader/scope10/public-evidence.json` lưu SHA-256 của dataset, live results, review và transformation logs gốc. Dataset 30 câu đã khóa, phiếu duyệt, audit nhãn, live JSONL và review CSV có quote được giữ local, Git ignore; bản public không thay thế dataset để chạy lại evaluation. Không đưa `stack/`, `cache/` hoặc log thử nghiệm vào PR.

## Internal evidence after cleanup

The six original case, dataset review, live response, human review and label audit files are preserved byte-for-byte outside this repository in the cleanup backup, under the same `data/evaluation/rag/` relative paths. The backup's `backup-manifest.json` records sizes, SHA-256 hashes and original Git status. Public derivatives, retrieval results, sweep, metrics, protocol and approval remain here. This storage change does not rerun or alter the frozen evaluation.

The runner accepts `--private-dir <backup-root>/data/evaluation/rag` for restricted cases, live responses, review and cache while `--eval-dir data/evaluation/rag` continues to resolve public artifacts. For a future authorized data check: `python api/scripts/evaluate_rag.py validate --private-dir <private-dir> --snapshot <snapshot>`. Do not use `report` to rewrite the locked results during this cleanup.
