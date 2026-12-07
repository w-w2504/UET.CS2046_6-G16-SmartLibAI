# Dữ liệu SmartLibAI

**Bản hiện hành:** Scope10 có 306 sách trong catalog và 306 vector sách, 10 tác phẩm toàn văn, 94 mục đọc và 1.385 vector đoạn trong 10 chỉ mục RAG. Snapshot đánh giá `local-rag-scope10-rc1` có manifest SHA-256 `28388dc76381eb60c1c41ec7c6b1adc95df7bdf8e6127418982b31fdeb82c4ba`. Snapshot runtime và model cache không được commit; cần kiểm quyền phân phối trước khi bàn giao dữ liệu toàn văn.

## Tìm đúng dữ liệu

| Thư mục | Vai trò |
|---|---|
| `raw/` | Catalog 306 sách và batch mẫu dùng cho kiểm thử |
| `snapshots/local-rag-scope10-rc1/` | Snapshot runtime cuối, chỉ ở máy vận hành và Git ignore |
| `reader/scope10/` | Checksum, provenance, giới hạn quyền và [hướng dẫn rebuild chính](reader/scope10/README.md) |
| [`../evaluation/`](../evaluation/RAG.md) | Ba báo cáo cuối; protocol và artifact chi tiết nằm trong archive nội bộ được dẫn tại báo cáo |
| `reports/` | Đích ghi report khi chạy công cụ local; output được Git ignore |
| `control/` | Trạng thái kích hoạt runtime, bỏ qua trong Git |

Mỗi snapshot có manifest riêng, không trộn file giữa các ID. Các gói demo và input lịch sử nằm trong archive nội bộ được dẫn từ ba báo cáo cuối.

## Rebuild từ clean checkout

Cài dependencies theo [README gốc](../README.md), chuẩn bị cache `intfloat/multilingual-e5-small` đúng revision, rồi khôi phục Reader v4 từ archive nội bộ theo [hướng dẫn Scope10](reader/scope10/README.md#nguồn-reader-v4-để-dựng-lại). Entrypoint là `pipeline/scripts/rebuild_scope10_from_handoff.py` với `--reader-v4`, `--output-root`, `--work-root` và `--tokenizer-cache`. Script kiểm tra đầu vào, SQLite, mapping, số vector, 94 mục đọc, 1.385 chunk và hash của 14 payload. Nó từ chối ghi đè snapshot đã tồn tại.

Bản release đã đánh giá được bàn giao ngoài Git sau khi kiểm quyền; với bản đó phải kiểm SHA-256 manifest ở trên và từng payload theo `reader/scope10/checksums.json`. Bản rebuild mới có thể có manifest hash khác do metadata build, dù payload được đối chiếu đúng. Cách validate, activate và rollback nằm trong [hướng dẫn triển khai](../documents/DEPLOY.md).

Bundle r8, Reader demo 20 tác phẩm và input đời cũ được giữ trong archive nội bộ theo đường dẫn gốc. Chúng không thay thế Reader v4 hoặc snapshot Scope10. File toàn văn gốc chỉ dùng theo provenance và quyền ghi trong `reader/scope10/NOTICE.md`.
