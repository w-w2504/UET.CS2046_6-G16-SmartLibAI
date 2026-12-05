# Dữ liệu SmartLibAI

Corpus Reader/RAG phát hành có tối thiểu 10 `work_id` toàn văn; catalog có tối thiểu 200 sách, không giới hạn tối đa 300. Bản scope10 giữ 306 sách và 10 tác phẩm đã nghiệm thu. Hồ sơ, provenance và bàn giao nằm tại [reader/scope10](reader/scope10/README.md). Các mô tả snapshot 20 tác phẩm bên dưới là lịch sử của bản demo trước, không phải số liệu của RC scope10.

[Catalog chính](raw/catalog.jsonl) chứa 306 ấn bản, gộp danh mục Search r8 và Reader theo `book_id`. Với ba ấn bản có mặt ở cả hai bộ, catalog dùng metadata và tóm tắt của r8, bổ sung nguồn toàn văn đã duyệt của Reader. Biên tập danh mục tại đây và dùng bộ nhãn trong [taxonomy chung](taxonomy.json).

[Manifest chung](manifest.json) ghi đường dẫn, phạm vi sử dụng, kích thước và SHA-256 của các gói bàn giao. Các nhóm `catalog`, `search_r8` và `reader_demo` là đầu mối của bản demo hiện tại.

| Chức năng | Đường dẫn trong manifest chung | Dữ liệu phục vụ |
| --- | --- | --- |
| Danh mục, Search và Recommendation | `groups.search_r8.snapshot` | 289 ấn bản có vector, 286 đủ điều kiện tìm và gợi ý trong demo nội bộ |
| Reader | `groups.reader_demo.snapshot` | `reader-demo-v1`, 20 tác phẩm, 1.020 mục đọc, phạm vi localhost tại Việt Nam |

Catalog chính là đầu vào để biên tập. API đọc SQLite và FAISS đã đóng băng trong từng snapshot. Khi thay catalog phục vụ, cần build snapshot mới và kiểm lại mapping, quyền nguồn và hash. Mỗi snapshot có `manifest.json` riêng, đi cùng dữ liệu khi nạp hoặc khôi phục. Tên thư mục snapshot là ID mà API và SQLite cùng sử dụng. [Hướng dẫn triển khai](../documents/DEPLOY.md) · [Hồ sơ nguồn Reader](archive/input/reader/integrated-20/NOTICE.md)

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
- Giữ snapshot cũ để rollback. Chỉ dọn snapshot khi đã xác nhận không active, không đang nạp và không còn request sử dụng. [Cập nhật và khôi phục](../documents/DEPLOY.md#cập-nhật-và-khôi-phục)
- `ai-library validate --snapshot ID` kiểm SQLite, hash, mapping và FAISS. `activate` và `rollback` chờ API xác nhận trên cùng thư mục control. Khi hết thời gian chờ, kiểm `activation_result.json`, `active.json` và log API trước khi gửi lại.

## Build snapshot Reader

Từ thư mục gốc trên Windows, chạy lệnh sau với môi trường `.venv` đã xác minh ICU 79.1 và CLDR 49.0.

```powershell
$env:PYTHONPATH = "$PWD\pipeline"
.\.venv\Scripts\python.exe -m ai_library.cli build --snapshot reader-local-v2 --cldr-version 49.0
```

Lệnh lấy nội dung từ `data/raw/chapters.jsonl` và metadata, taxonomy, registry, hồ sơ duyệt của 20 tác phẩm từ `data/archive/input/reader/integrated-20/`. Khi tất cả kiểm tra đạt, pipeline công bố `catalog.sqlite` và `manifest.json` tại `data/snapshots/reader-local-v2/`. API có thể mở ngay bản này khi gọi với `snapshot_id=reader-local-v2`. Trên môi trường dùng bản ICU khác, truyền phiên bản CLDR đã xác minh của môi trường đó.

`chapters.jsonl` chứa toàn văn nên được giữ cục bộ. Trên checkout mới, thêm `--restore-chapters-from data/demo/reader/reader-demo-v1` vào lệnh để phục hồi file nếu chưa có rồi build trong cùng lượt. Tệp phục hồi khớp nội dung chương và đoạn của snapshot Reader. Manifest chung ghi riêng hash của tệp phục hồi và hash của tệp nguồn C41.

Cách build thủ công dùng `python -m ai_library.reader_snapshot` với `--batch`, `--output-dir`, `--snapshot` và `--cldr-version`. Builder mặc định đọc chương trong batch. Để dùng file chương chung, truyền thêm `--chapters data/raw/chapters.jsonl`.

## Build snapshot demo gộp

Builder đọc catalog chính, lấy chương và nguồn toàn văn từ snapshot Reader đã kiểm, rồi tái sử dụng các vector còn khớp với mô tả trong r8. Các bản ghi mới hoặc đã sửa mô tả được mã hóa lại bằng E5 đúng revision. Trên checkout mới, chuẩn bị `.venv` với các phụ thuộc của API và pipeline, ICU khớp với manifest Reader, và cache E5. Đặt ID mới cho mỗi lần build. [Thiết lập môi trường và cache E5](../README.md#dành-cho-người-phát-triển)

```powershell
$env:PYTHONPATH = "$PWD\pipeline;$PWD\api"
$env:SMARTLIBAI_CORE_MODELS = "$PWD\models"
.\.venv\Scripts\python.exe -m ai_library.local_core_snapshot `
  --reader data/demo/reader/reader-demo-v1 `
  --search data/demo/search/r8/snapshot/p4-w03-c38-reviewed-r8-20261122 `
  --model-root $env:SMARTLIBAI_CORE_MODELS `
  --output-dir data/snapshots/local-core-v2
```

Ảnh Docker API đọc snapshot gộp khi `SMARTLIBAI_LOCAL_CORE=true` và `PUBLIC_ORIGIN` trỏ tới loopback. [Nạp và chạy snapshot gộp](../documents/DEPLOY.md#chạy-docker-trên-localhost)

### Đối chiếu ba ấn bản cuối

Metadata và mô tả tự biên tập của ba ấn bản đã được duyệt theo SPEC 3.2 để dùng trong demo nội bộ. Snapshot `local-core-v2` dùng đủ 306 mô tả và phục vụ toàn văn của 20 tác phẩm đã có hồ sơ nguồn riêng.

- **Giải pháp công nghệ IoTs** dùng tên tác giả đầy đủ Đặng Lê Bảo Chương. [Giới thiệu sách của UIT](https://thuvien.uit.edu.vn/bai-viet/sach-chuyen-khao-giai-phap-cong-nghe-io-ts-su-dung-ky-thuat-du-lieu-lon-va-tri-tue-nhan-tao-cho-do-thi-thong-minh) · [Danh sách giảng viên UIT](https://nc.uit.edu.vn/giang-vien)
- **Bài học lịch sử** ghi Will và Ariel Durant theo nhà xuất bản nguyên tác, giữ liên kết thư mục với bản Lá Bối 1972. [Nhà xuất bản Simon & Schuster](https://www.simonandschuster.com/books/The-Lessons-of-History/Will-Durant/9781439149959) · [Danh mục dịch phẩm Nguyễn Hiến Lê](https://vietbao.com/a309726/tac-pham-nguyen-hien-le)
- **Mối tình Rômêô Juliét** ghi Hoàng Kim Quang cho bản tiếng Việt 1974 trong mô tả. Phần tóm tắt cốt truyện được giới hạn ở nguyên tác Shakespeare. [Đối chiếu ấn bản Việt](https://phanxipang.wordpress.com/2012/12/24/noel/) · [Văn bản nguyên tác tại Folger](https://www.folger.edu/explore/shakespeares-works/romeo-and-juliet/read/)
