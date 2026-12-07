# Kết quả kiểm thử kỹ thuật

- `search-evaluation/verify_test_artifacts.py`: PASS. TEST v2 đúng checksum lock; 30 truy vấn, 29 có pool, TEST-030 không có ứng viên; 889 cặp không trùng; 187 cặp chấm chéo đạt tối thiểu 20% trên từng truy vấn có ứng viên; workbook đọc lại khớp ID, title, summary và không có method/rank/score hay nhãn giả.
- `search-evaluation/check_ai_progress.py` và `merge_test_ai.py`: PASS. 889/889 cặp AI từ các checkpoint không trùng; workbook AI đọc lại khớp ID, title, summary. Nhãn cuối được nhập riêng từ workbook chấm chính, chấm chéo và adjudication.
- `search-evaluation/import_test_final.py`: PASS. 889 nhãn cuối hợp lệ, metadata khớp pool; 187 cặp chấm chéo khớp sample và đạt ≥20% từng query có ứng viên; ba bất đồng TEST-024 được giữ nhãn cuối 0 với decision note. Thiếu adjudicator ID/thời điểm riêng.
- `search-evaluation/verify_frozen_metrics.py --release`: PASS. Bộ PR không có score tái tính đúng metric DEV và TEST cuối, gồm TEST-030.
- `pytest -q search-evaluation/test_evaluation_toolkit.py api/tests/test_search.py api/tests/test_snapshot_operations.py api/tests/test_contract_models.py api/tests/test_contract_http.py api/tests/test_classroom_search.py` với `PYTHONPATH=api;pipeline;pipeline/scripts`: **171 passed** (40,28 s). Bao gồm Search API, filtering, snapshot loading, deterministic ranking, empty candidates, weak match, errors, contracts và toolkit.
- Chưa đo latency Search API trên VM tham chiếu, nên không có P50/P95 hoặc kết luận N01. Chưa tích hợp RRF vào Search API: E5 đạt nDCG và P@5 cao hơn RRF trên nhãn TEST cuối.
- Branch hiện tại có 176 commit kể từ merge base với `origin/main`, gồm lịch sử ngoài Search. Không chuẩn bị PR trực tiếp từ nhánh này nếu chưa tách lineage.
