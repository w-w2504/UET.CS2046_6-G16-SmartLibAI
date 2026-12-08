# Dữ liệu SmartLibAI

**Bản phục vụ:** `public-rag-scope10-v1` có 300 sách, 10 tác phẩm toàn văn, 94 mục đọc và 1.385 vector đoạn trong 10 chỉ mục RAG. Local và VM dùng bản này. Bộ Scope10 trước khi đóng gói công khai có 306 sách và dùng cho đánh giá, dựng lại dữ liệu. Các gói snapshot và model cache được bàn giao riêng ngoài Git.

## Tìm đúng dữ liệu

| Thư mục | Vai trò |
|---|---|
| `raw/` | Catalog 306 sách và batch mẫu dùng cho kiểm thử |
| `snapshots/public-rag-scope10-v1/` | Snapshot phục vụ trên local và VM |
| `snapshots/local-rag-scope10-rc1/` | Bộ Scope10 306 sách dùng khi đối chiếu đánh giá hoặc dựng lại bản công khai |
| `reader/scope10/` | Checksum, provenance, giới hạn quyền và [hướng dẫn rebuild chính](reader/scope10/README.md) |
| [`../evaluation/`](../evaluation/RAG.md) | Ba báo cáo cuối; protocol và artifact chi tiết nằm trong archive nội bộ được dẫn tại báo cáo |
| `reports/` | Đích ghi report khi chạy công cụ local; output được Git ignore |
| `control/` | Trạng thái kích hoạt runtime, bỏ qua trong Git |

Mỗi snapshot có manifest riêng, không trộn file giữa các ID. Các gói demo và input lịch sử nằm trong archive nội bộ được dẫn từ ba báo cáo cuối.

Dùng `python -m ai_library.public_snapshot --help` để đóng gói bản công khai từ bộ Scope10 306 sách và hồ sơ duyệt khớp với manifest nguồn. Lệnh giữ 10 tác phẩm toàn văn và xuất 300 sách cùng các chỉ mục.

## Rebuild từ clean checkout

Cài dependencies theo [README gốc](../README.md), chuẩn bị cache `intfloat/multilingual-e5-small` đúng revision, rồi khôi phục Reader v4 từ archive nội bộ theo [hướng dẫn Scope10](reader/scope10/README.md#nguồn-reader-v4-để-dựng-lại). Entrypoint là `pipeline/scripts/rebuild_scope10_from_handoff.py` với `--reader-v4`, `--output-root`, `--work-root` và `--tokenizer-cache`. Script kiểm tra đầu vào, SQLite, mapping, số vector, 94 mục đọc, 1.385 chunk và hash của 14 payload. Nó từ chối ghi đè snapshot đã tồn tại.

Bản release đã đánh giá được bàn giao ngoài Git sau khi kiểm quyền; với bản đó phải kiểm SHA-256 manifest ở trên và từng payload theo `reader/scope10/checksums.json`. Bản rebuild mới có thể có manifest hash khác do metadata build, dù payload được đối chiếu đúng. Cách validate, activate và rollback nằm trong [hướng dẫn triển khai](../documents/DEPLOY.md).

Bundle r8, Reader demo 20 tác phẩm và input đời cũ được giữ trong archive nội bộ theo đường dẫn gốc. Chúng không thay thế Reader v4 hoặc snapshot Scope10. File toàn văn gốc chỉ dùng theo provenance và quyền ghi trong `reader/scope10/NOTICE.md`.
