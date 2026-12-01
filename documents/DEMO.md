# Hướng dẫn trình diễn SmartLibAI

Bản demo nội bộ gồm danh mục, tìm kiếm ngữ nghĩa, gợi ý theo nội dung và đọc theo chương. RAG nằm ngoài phạm vi trình diễn. Search và Recommendation dùng E5 offline, cùng bộ dữ liệu r8. Reader dùng bộ 20 tác phẩm riêng. [Catalog chính](../data/raw/catalog.jsonl) · [Manifest chung](../data/manifest.json)

## Mở bản demo đã chuẩn bị

Các địa chỉ dưới đây dùng trên máy trình diễn sau khi Docker đã khởi động hai cấu hình localhost.

| Phần trình diễn | Địa chỉ | Dữ liệu |
| --- | --- | --- |
| Danh mục và tìm kiếm | [Khám phá](https://localhost:54465/) · [Tìm kiếm](https://localhost:54465/search) | 289 sách, 286 đủ điều kiện tìm và gợi ý |
| Gợi ý sách | [Gợi ý](https://localhost:54465/recommendations) | Cùng bộ với tìm kiếm |
| Đọc toàn văn | [Danh mục Reader](https://localhost:54464/?snapshot_id=reader-demo-v1) | 20 tác phẩm, 1.020 mục đọc |

Hai chế độ dùng snapshot riêng. Khi chuyển từ tìm hoặc gợi ý sang trình đọc trong buổi demo, mở địa chỉ Reader ở bảng trên.

## Kiểm trước buổi trình diễn

1. Dựng hoặc khởi động hai cấu hình localhost bằng Docker Compose. Lấy đường dẫn snapshot lần lượt từ `groups.search_r8.snapshot` và `groups.reader_demo.snapshot`. Chuẩn bị cache E5 đúng revision cho cấu hình tìm kiếm và gợi ý. Caddy dùng CA nội bộ của từng cấu hình để phục vụ HTTPS. [Manifest chung](../data/manifest.json) · [Hướng dẫn Docker](../specs/p4/week-03/C46.md#chạy-bản-kiểm-localhost)
2. Gọi `/api/v1/health` ở cổng 54465. Kiểm `catalog_ready`, `search_ready` và `recommend_ready` đều là `true`. `rag_ready=false` phù hợp với phạm vi demo. Nếu model còn nạp, đợi rồi kiểm lại các cờ.
3. Ở cổng 54464, mở danh mục bằng URL có `snapshot_id` ở trên. Kiểm danh mục trả 20 tác phẩm, sau đó mở mục lục và một chương. Cấu hình Reader dùng snapshot chỉ định trong URL, nên phép kiểm dựa vào danh mục và chương đọc thực tế.

## Luồng trình diễn

1. Mở **Tìm kiếm**, nhập một nhu cầu đọc bằng tiếng Việt. Cho thấy kết quả xếp hạng và thử một bộ lọc tác giả hoặc thể loại.
2. Từ danh mục chọn 1–3 sách làm đầu vào gợi ý. Mở **Gợi ý**, xem lý do của một kết quả và mở chi tiết sách.
3. Mở **Danh mục Reader** ở tab riêng. Chọn một tác phẩm, mở một mục trong mục lục rồi dùng nút chuyển mục trước hoặc sau.

Dữ liệu Reader được dùng theo phạm vi localhost tại Việt Nam ghi trong hồ sơ nguồn. Khi nhóm chọn môi trường khác, đối chiếu phạm vi sử dụng của từng bộ trước khi bàn giao. [Hồ sơ nguồn Reader](../data/archive/input/reader/integrated-20/NOTICE.md)
