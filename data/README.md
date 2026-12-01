# Dữ liệu SmartLibAI

[Catalog chính](raw/catalog.jsonl) chứa 306 ấn bản, gộp danh mục Search r8 và Reader theo `book_id`. Với ba ấn bản có mặt ở cả hai bộ, catalog dùng metadata và tóm tắt của r8, bổ sung nguồn toàn văn đã duyệt của Reader. Biên tập danh mục tại đây và dùng bộ nhãn trong [taxonomy chung](taxonomy.json).

[Manifest chung](manifest.json) ghi đường dẫn, phạm vi sử dụng, kích thước và SHA-256 của các gói bàn giao. Các nhóm `catalog`, `search_r8` và `reader_demo` là đầu mối của bản demo hiện tại.

| Chức năng | Đường dẫn trong manifest chung | Dữ liệu phục vụ |
| --- | --- | --- |
| Danh mục, Search và Recommendation | `groups.search_r8.snapshot` | 289 ấn bản có vector, 286 đủ điều kiện tìm và gợi ý trong demo nội bộ |
| Reader | `groups.reader_demo.snapshot` | `reader-demo-v1`, 20 tác phẩm, 1.020 mục đọc, phạm vi localhost tại Việt Nam |

Catalog chính là đầu vào để biên tập. API đọc SQLite và FAISS đã đóng băng trong từng snapshot. Khi thay catalog phục vụ, cần build snapshot mới và kiểm lại mapping, quyền nguồn và hash. Mỗi snapshot có `manifest.json` riêng theo [SPEC 14.6](../documents/SPEC.md), đi cùng dữ liệu khi nạp hoặc khôi phục. Các mã như `p4-w03-c38-reviewed-r8-20261122` bên trong `snapshot/` là ID mà API và SQLite cùng sử dụng. Xem [cách chạy demo](../documents/DEMO.md) và [hồ sơ nguồn Reader](archive/input/reader/integrated-20/NOTICE.md).

## Cấu trúc dữ liệu

| Mục | Chức năng |
| --- | --- |
| `raw/` | Catalog chính, `chapters.jsonl` phục vụ build Reader cục bộ và lô mẫu phục vụ frontend, pipeline và kiểm thử. |
| `demo/` | SQLite, FAISS và vector đang dùng để chạy hoặc kiểm tra demo Search và Reader. |
| `archive/input/` | Lô nguồn đã đóng băng để đối chiếu vector, kiểm thử hoặc truy vết quyền. |
| `archive/demo/` | Snapshot cũ còn được dùng cho kiểm thử hồi quy. |
| `evaluation/` | Bộ câu truy vấn, pool ứng viên và báo cáo đánh giá. |
| `reports/` | Báo cáo theo chức năng và hồ sơ kiểm tra. |
| `snapshots/` | Snapshot được chuẩn bị để API nạp trong môi trường chạy. |
| `control/` | Trạng thái kích hoạt và registry của môi trường chạy. |

Chạy `python pipeline/scripts/verify_p4_week3.py --component demo` để đối chiếu manifest, catalog và hai snapshot. Manifest gốc trong archive và báo cáo có SHA-256 ghi nhận từng lần bàn giao. [Bảng đường dẫn](path-migrations.json) giúp mở lại các tham chiếu cũ trong các báo cáo đó. Để tái lập C39, dùng Git `06f676d` và bộ nhãn của lần đánh giá gốc. [Hồ sơ đánh giá Search](evaluation/search/report_search_eval.md)

## Vòng đời snapshot

- `reader-demo-v1` được tạo từ bản Reader đã nghiệm thu bằng cách đổi ID trên bản sao SQLite, kiểm toàn bộ bản ghi và tính lại hash. Bản trước nằm trong `archive/demo/reader/` để truy vết và khôi phục. [Manifest chung](manifest.json)
- Khi cập nhật nội dung Reader, build với ID mới bằng lệnh ở mục bên dưới. Producer từ chối ghi đè snapshot đã có. Khi chạy demo, API nạp bản snapshot được mount tại `/data/snapshots`. [Producer Reader](../pipeline/ai_library/reader_snapshot.py)
- Thư mục cũ được giữ cho đến khi người vận hành dọn. Theo SPEC, chỉ xóa snapshot đã xác nhận không active, không đang nạp và không còn request sử dụng. Lệnh `ai-library remove` hiện kiểm một phần điều kiện và in trạng thái, thao tác xóa tệp chưa được triển khai. [SPEC 14.6](../documents/SPEC.md)

## Build snapshot Reader

Từ thư mục gốc trên Windows, chạy lệnh sau với môi trường `.venv` đã xác minh ICU 79.1 và CLDR 49.0.

```powershell
$env:PYTHONPATH = "$PWD\pipeline"
.\.venv\Scripts\python.exe -m ai_library.cli build --snapshot reader-local-v2 --cldr-version 49.0
```

Lệnh lấy nội dung từ `data/raw/chapters.jsonl` và metadata, taxonomy, registry, hồ sơ duyệt của 20 tác phẩm từ `data/archive/input/reader/integrated-20/`. Khi tất cả kiểm tra đạt, pipeline công bố `catalog.sqlite` và `manifest.json` tại `data/snapshots/reader-local-v2/`. API có thể mở ngay bản này khi gọi với `snapshot_id=reader-local-v2`. Trên môi trường dùng bản ICU khác, truyền phiên bản CLDR đã xác minh của môi trường đó.

`chapters.jsonl` chứa toàn văn nên được giữ cục bộ. Trên checkout mới, thêm `--restore-chapters-from data/demo/reader/reader-demo-v1` vào lệnh để phục hồi file nếu chưa có rồi build trong cùng lượt. Tệp phục hồi khớp nội dung chương và đoạn của snapshot Reader. Manifest chung ghi riêng hash của tệp phục hồi và hash của tệp nguồn C41.

Cách build thủ công dùng `python -m ai_library.reader_snapshot` với `--batch`, `--output-dir`, `--snapshot` và `--cldr-version`. Builder mặc định đọc chương trong batch. Để dùng file chương chung, truyền thêm `--chapters data/raw/chapters.jsonl`.
