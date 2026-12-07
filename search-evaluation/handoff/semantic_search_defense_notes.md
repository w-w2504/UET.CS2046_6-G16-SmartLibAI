# Ghi chú bảo vệ Semantic Search

- **Tại sao E5?** Model đa ngữ phù hợp truy vấn tiếng Việt; trên TEST cuối E5 đạt nDCG 0.8110, cao hơn BM25 0.7542.
- **Tại sao FAISS?** `IndexFlatIP` tìm nhanh inner product của 306 vector sách chuẩn hóa; khi đó inner product tương ứng cosine.
- **BM25 là gì?** Bộ xếp hạng từ vựng và baseline trên cùng metadata, mạnh với từ/ngữ chính xác.
- **AI có dùng toàn văn?** Không. Search chỉ dùng nhan đề, tác giả, thể loại, chủ đề và tóm tắt; 10 sách có toàn văn không làm thay đổi similarity.
- **RRF hoạt động thế nào?** Cộng `w/(k+rank)` từ E5 và BM25, sách vắng trong một thứ hạng nhận 0; hòa điểm theo book_id.
- **Tại sao DEV/TEST?** DEV chọn cấu hình; trọng số/k/depth được khóa trước TEST, không tuning từ TEST.
- **Tại sao nDCG@10?** Có xét cả mức relevance 0/1/2 và vị trí trong 10 kết quả đầu; P@5 bổ sung tỷ lệ sách liên quan ở 5 vị trí đầu.
- **Nhãn được tạo thế nào?** AI đề xuất mù; workbook cuối có 889 nhãn của người chấm chính. Mẫu 187 cặp của người chấm chéo độc lập đạt ≥20% mỗi query có ứng viên. Ba bất đồng TEST-024 giữ 0; người chịu trách nhiệm Hoàng Kim Ngân xác nhận bổ sung trực tiếp lúc `2026-12-07T12:04:14+07:00`. Không suy diễn thời điểm quyết định ban đầu.
- **Có sử dụng AI hỗ trợ chấm?** Có, AI đề xuất 889 cặp từ metadata; nhãn cuối khác AI ở 9 cặp. Metric TEST cuối không dùng file đề xuất AI.
- **Có vượt baseline?** E5 cao hơn BM25 trên TEST cuối: nDCG 0.8110 so 0.7542, P@5 0.3933 so 0.3400. RRF không vượt E5 nên giữ E5.
- **Hạn chế của bộ dữ liệu?** 306 sách, metadata có thể thiếu nội dung; pool top-20 không đo được recall toàn corpus. TEST-030 không có ứng viên sau filter. Benchmark Docker/WSL2 local trên 306 sách: P95 Search 939,6 ms, Recommendation 3293,4 ms, mỗi endpoint 0/100 lỗi. N01 chưa đo trên VM tham chiếu; Recommendation vượt ngưỡng local 1 giây.
