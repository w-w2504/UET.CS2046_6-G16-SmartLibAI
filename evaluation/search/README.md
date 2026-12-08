# TEST cân bằng cho SmartLibAI Search

Bộ TEST v3 có **30 truy vấn** trên danh mục Scope10. Hai nhóm có số câu bằng nhau để so sánh khả năng tìm theo nhu cầu và tìm một đầu sách đã biết.

| Nhóm | Số câu | Phạm vi |
| --- | ---: | --- |
| Mô tả nhu cầu | 15 | Sách kỹ thuật, lịch sử, tâm lý, kỹ năng và văn học |
| Tìm nhan đề | 15 | 5 nhan đề chính xác, 5 đoạn nhan đề và 5 biến thể khi gõ |

Mỗi nhóm có một câu lọc theo tác giả, một câu lọc theo thể loại và một câu lọc theo toàn văn. [Tệp truy vấn](queries_balanced_v3.tsv) giữ riêng ý định, cách gõ và bộ lọc. Mỗi câu có một `reference_book_id` đối chiếu với danh mục. Với câu mô tả nhu cầu, sách tham chiếu là một ứng viên dự kiến và người chấm vẫn xét mọi sách trong pool.

## Tạo bộ chấm

Chuẩn bị snapshot `local-rag-scope10-rc1` và model E5 trong `models/hub`. Chạy từ thư mục gốc bằng PowerShell. [Hướng dẫn dựng và xác minh Scope10](../../data/reader/scope10/README.md)

```powershell
$env:PYTHONPATH = 'api;pipeline'
$env:SMARTLIBAI_LOCAL_CORE = 'true'
.\.venv\Scripts\python.exe -B evaluation/search/prepare_test.py `
  --snapshot data/snapshots/local-rag-scope10-rc1 `
  --output data/reports/search-evaluation/balanced-v3
```

Cả ba phương pháp dùng cùng snapshot, bộ lọc và đơn vị `book_id`. BM25 dùng biểu diễn năm dòng của E5, `k1=1.5` và `b=0.75` theo SPEC. RRF dùng top 20 của E5 và BM25 với trọng số 0,5 cho mỗi bên và hằng số 60. Khi bằng điểm, `book_id` nhỏ hơn đứng trước. Tỉ lệ 15/15 quyết định đóng góp của **mỗi nhóm truy vấn khi tổng hợp điểm**, còn trọng số RRF quyết định đóng góp của **mỗi phương pháp khi xếp hạng sách** trong một câu.

| Tệp sinh ra | Cách dùng |
| --- | --- |
| `annotation_primary.tsv` | Chấm hợp top 20 của E5 và BM25, có thêm sách tham chiếu nếu cả hai phương pháp bỏ sót |
| `annotation_crosscheck.tsv` | Người chấm thứ hai đánh giá độc lập tối thiểu 20% số cặp của từng truy vấn |
| `rankings_private.tsv`, `references_private.tsv` | Dành cho người tổng hợp kết quả |
| `manifest.json` | Ghi hash của truy vấn, snapshot và các tệp đầu ra để đối chiếu khi chấm |

Mỗi người chấm nhận tệp annotation tương ứng. Trong tệp này, thứ tự sách đã được xáo và các cột phương pháp, thứ hạng, sách tham chiếu được ẩn. Chấm **2** khi đáp ứng trực tiếp, **1** khi đáp ứng một phần, **0** khi không đáp ứng. Với câu nhan đề, đánh giá theo đầu sách người đọc muốn tìm. Sau khi xử lý bất đồng, báo nDCG@10 và P@5 cho từng nhóm và toàn bộ 30 câu. Báo thêm Hit@1 cho nhóm nhan đề để thấy bao nhiêu lần sách cần tìm đứng đầu.

[Báo cáo Semantic Search](../SEMANTIC_SEARCH.md#17-kết-quả-trên-test-cân-bằng-v3) lưu số tổng hợp chấm tay của Hybrid và bảng chi tiết từ lần AI chấm tạm. Phiếu chấm tay đã thất lạc. Hai tệp annotation trong quy trình chấm dùng để ghi nhãn và đối chiếu giữa người chấm. Các trọng số được chọn trên DEV và khóa trước khi tính điểm TEST v3.

## Chọn thuật toán trong backend

Backend bản phát hành chọn `search_service = SearchService(rank_hybrid)` trong [SearchService](../../api/src/services/search.py). Ba hàm `rank_e5`, `rank_bm25` và `rank_hybrid` dùng cùng tập ấn bản đã lọc và trả danh sách `book_id` theo thứ hạng. Công cụ đánh giá dùng cùng bộ lọc, hàm xếp hạng E5, hàm xếp hạng BM25 và phép gộp RRF.

Hybrid dùng ngưỡng cosine của E5 để đặt `weak_match`. BM25 thuần báo `weak_match` khi điểm từ khóa cao nhất bằng 0. Endpoint và schema Search dùng chung cho cả ba cách.
