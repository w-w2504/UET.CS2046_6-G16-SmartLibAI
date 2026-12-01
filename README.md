# SmartLibAI

SmartLibAI là thư viện sách tiếng Việt cho môn Trí tuệ nhân tạo (CS2046). Người đọc có thể tìm sách theo nhu cầu, nhận gợi ý từ sách đã chọn và đọc toàn văn theo chương.

## Demo nội bộ

| Chức năng | Dữ liệu trình diễn |
| --- | --- |
| Danh mục, tìm kiếm và gợi ý | 306 ấn bản đã duyệt metadata và mô tả để dùng trong demo |
| Đọc toàn văn | 20 tác phẩm, 1.020 mục đọc trong cùng snapshot |

[Hướng dẫn trình diễn](documents/DEMO.md) ghi địa chỉ localhost, cách kiểm hệ thống và thứ tự thao tác. [Danh mục dữ liệu](data/README.md) chỉ rõ bộ cần dùng cho từng chức năng.

Hỏi đáp RAG nằm ngoài phạm vi demo. FR-05 thuộc yêu cầu nghiệm thu của [đặc tả gốc](documents/SPEC.md).

## Cấu trúc dự án

| Thư mục | Vai trò |
| --- | --- |
| [`web/`](web/README.md) | Giao diện React và Vite, cùng bộ kiểm trình duyệt |
| `api/` | FastAPI cho Catalog, Search, Recommendation và Reader |
| [`pipeline/`](pipeline/README.md) | Kiểm dữ liệu đầu vào, sinh vector E5, đóng gói SQLite và FAISS |
| [`contracts/`](contracts/README.md) | Hợp đồng API và dữ liệu kiểm thử |
| [`data/`](data/README.md) | Các bộ dữ liệu, chỉ mục và hồ sơ đánh giá |

Caddy phục vụ web qua HTTPS và chuyển `/api/v1` đến FastAPI trong mạng Compose. Search và Recommendation dùng E5 trên CPU. SQLite cung cấp danh mục và chương đọc. FAISS tìm các vector gần nhất.

## Dành cho người phát triển

- **Docker.** Từ thư mục gốc, chạy `docker compose config --quiet` và `docker compose build api web`. Dùng cấu hình loopback khi thử dữ liệu nội bộ. [Dựng và kiểm Caddy](specs/p4/week-03/C46.md#chạy-bản-kiểm-localhost)
- **API.** Cài `pip install -r api/requirements.txt -r pipeline/requirements-embedding.txt` và `pip install -e ./pipeline` trong môi trường Python của dự án. Từ thư mục gốc chạy `uvicorn src.main:app --app-dir api --reload --port 8000`.
- **Kiểm thử ICU.** Các bộ dependencies kiểm thử API khai báo PyICU trực tiếp. Trên Linux cần `libicu-dev`, `pkg-config`, trình biên dịch C++ và header khớp phiên bản Python đang dùng trước khi cài bằng pip. CI kiểm tra `import icu` trước khi chạy test để không bỏ qua kiểm chứng thứ tự tiếng Việt vì thiếu thư viện.
- **Web.** Từ `web/`, chạy `npm ci` và `npm run dev` để nối API thật. Dùng `npm run dev:demo` nếu muốn thử giao diện với dữ liệu mẫu. [Cách chạy frontend](web/README.md)
- **E5.** Chuẩn bị cache trong `models/hub/models--intfloat--multilingual-e5-small/` với revision `fd1525a9fd15316a2d503bf26ab031a61d056e98`, đủ trọng số và tokenizer. `MODEL_ROOT` là thư mục chứa `hub/`. Compose mount `./models` chỉ đọc. [Cấu hình encoder](pipeline/ai_library/e5_encoder.py)
- **Pipeline.** Từ thư mục gốc, dùng `ai-library import --batch data/raw/sample_batch --metadata-only` để kiểm catalog mẫu. Lệnh `ai-library build` dựng và kiểm được snapshot Reader. [Cách build Reader](data/README.md#build-snapshot-reader) · [Hợp đồng phát hành](documents/SPEC.md#142-phát-hành-và-phục-hồi-snapshot)

## Tra cứu kỹ thuật

- [Vector sở thích](documents/C09.md), [xếp hạng gợi ý](documents/C13.md), [API gợi ý](documents/C17.md), [kiểm thử HTTP](documents/C23.md) và [giao diện gợi ý](documents/C27.md).
- [Công cụ đánh giá gợi ý](documents/C31-C33-code-guide.md) và [báo cáo chất lượng tìm kiếm](data/evaluation/search/report_search_eval.md).
- Chất lượng gợi ý đạt ngưỡng số liệu trên bộ test đã chốt. Nghiệm thu báo cáo còn chờ. [C40](documents/C40.md) · [Xác nhận protocol](documents/C40-protocol-addendum.md) · [Trạng thái bàn giao](documents/C40-handoff.md)
- Hiệu năng gợi ý đã đạt mục tiêu độ trễ local trên 289 sách. N01 còn điều kiện 300 sách, VM và P1 kiểm chéo. [C44](documents/C44.md)
- Kiểm thử UX gợi ý trên mobile và desktop, gồm điều hướng, trạng thái lỗi và phần P3 kiểm chéo còn mở. [C48](documents/C48.md)
- [Hồ sơ triển khai FAISS, Reader và Docker theo tuần](specs/p4/README.md).
