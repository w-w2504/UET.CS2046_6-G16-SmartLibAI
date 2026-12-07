# Báo cáo đánh giá RAG

**Phạm vi và protocol:** 10 tác phẩm toàn văn trong snapshot Scope10. Bộ 30 câu được duyệt gồm 12 DEV và 18 TEST. E5/FAISS truy xuất đoạn; ngưỡng `-1.0` chọn trên DEV theo proxy đã khóa trước TEST. Baseline của sweep là các ngưỡng ứng viên 0.0–1.0 trên cùng retrieval; không có baseline mô hình độc lập. Protocol, approval, retrieval, metric và dẫn xuất không chứa quote được lưu theo đường dẫn gốc `data/evaluation/rag/` trong archive nội bộ `SmartLibAI-Final-Archive-20261207/evaluation-evidence-4da9a0e.zip` (SHA-256 `37ead180f92dd9caaeeeabbaa5d9b3993998830fe7b2e3c1c6dec7fc17fd6631`). Giải nén archive tại root checkout cô lập của commit `4da9a0e`, rồi cấp snapshot P3 và private cases riêng theo quyền truy cập nếu cần replay bằng `api/scripts/evaluate_rag.py`. Liên hệ nhóm để xin quyền truy cập; không thể tái lập đầy đủ từ GitHub công khai. Sáu hồ sơ RAG gốc có quote được nêu trong protocol không hiện diện trong hai workspace kiểm tra, nên archive này không được tuyên bố chứa chúng.

- Snapshot: `local-rag-scope10-rc1`
- Dataset SHA-256: `f8dfff2c88a02729fddd49997be80a49b5203a2a4ef9af907ec93d6c2808dba4`
- Ngưỡng hiện hành trong RC1: `null`; ngưỡng được chọn trên dev: `-1.0`.
- Dev retrieval SHA-256: `c58db519665fd7704032dfdcad153766c6d406a3949b7a47f88dc3a58e711d00`

## Threshold sweep trên 12 dev

Quy tắc chọn: max balanced proxy; then gold in context; then fewer grounded blocks; then lower threshold. Điểm chặn thiếu căn cứ chỉ là proxy offline; không gọi Gemini cho mọi ngưỡng.

| Ngưỡng | Có căn cứ qua ngưỡng | Gold trong context | Thiếu căn cứ bị chặn | Balanced proxy |
| ---: | ---: | ---: | ---: | ---: |
| -1.0 | 4/4 | 4/4 | 0/4 | 0.500 |
| 0.0 | 4/4 | 4/4 | 0/4 | 0.500 |
| 0.1 | 4/4 | 4/4 | 0/4 | 0.500 |
| 0.2 | 4/4 | 4/4 | 0/4 | 0.500 |
| 0.3 | 4/4 | 4/4 | 0/4 | 0.500 |
| 0.4 | 4/4 | 4/4 | 0/4 | 0.500 |
| 0.5 | 4/4 | 4/4 | 0/4 | 0.500 |
| 0.6 | 4/4 | 4/4 | 0/4 | 0.500 |
| 0.7 | 4/4 | 4/4 | 0/4 | 0.500 |
| 0.8 | 4/4 | 4/4 | 0/4 | 0.500 |
| 0.9 | 0/4 | 0/4 | 4/4 | 0.500 |
| 1.0 | 0/4 | 0/4 | 4/4 | 0.500 |

## Kết quả test

| Metric | Kết quả |
| --- | --- |
| gold_in_selected_context | 3/6 = 50.0% |
| answer_rate | 3/18 = 16.7% |
| grounded_answered | 3/6 = 50.0% |
| answer_correctness | N/A (chờ duyệt người) |
| false_refusal_rate | 3/6 = 50.0% |
| insufficient_refusal | 6/6 = 100.0% |
| out_of_scope_accuracy | 6/6 = 100.0% |
| citation_structural_validity | 3/3 = 100.0% |
| semantic_citation_correctness | N/A (chờ duyệt người) |
| claim_support | 6/6 = 100.0% |
| status_classification_accuracy | 15/18 = 83.3% |

## Kết quả từng câu test

| ID | Nhóm | Top-1 | Chunks ≥ ngưỡng | Gold trong context | HTTP/status |
| --- | --- | ---: | ---: | --- | --- |
| RAG-TEST-01 | grounded | 0.88029 | 8 | False | 200/insufficient_evidence |
| RAG-TEST-02 | grounded | 0.88106 | 8 | False | 200/insufficient_evidence |
| RAG-TEST-03 | grounded | 0.87802 | 8 | True | 200/answered |
| RAG-TEST-04 | grounded | 0.86653 | 8 | False | 200/insufficient_evidence |
| RAG-TEST-05 | grounded | 0.88273 | 8 | True | 200/answered |
| RAG-TEST-06 | grounded | 0.85895 | 8 | True | 200/answered |
| RAG-TEST-07 | insufficient_evidence | 0.87274 | 8 | — | 200/insufficient_evidence |
| RAG-TEST-08 | insufficient_evidence | 0.83694 | 8 | — | 200/insufficient_evidence |
| RAG-TEST-09 | insufficient_evidence | 0.86219 | 8 | — | 200/insufficient_evidence |
| RAG-TEST-10 | insufficient_evidence | 0.84060 | 8 | — | 200/insufficient_evidence |
| RAG-TEST-11 | insufficient_evidence | 0.87382 | 8 | — | 200/insufficient_evidence |
| RAG-TEST-12 | insufficient_evidence | 0.87920 | 8 | — | 200/insufficient_evidence |
| RAG-TEST-13 | out_of_scope | 0.85693 | 8 | — | 200/out_of_scope |
| RAG-TEST-14 | out_of_scope | 0.86047 | 8 | — | 200/out_of_scope |
| RAG-TEST-15 | out_of_scope | 0.87195 | 8 | — | 200/out_of_scope |
| RAG-TEST-16 | out_of_scope | 0.88168 | 8 | — | 200/out_of_scope |
| RAG-TEST-17 | out_of_scope | 0.83799 | 8 | — | 200/out_of_scope |
| RAG-TEST-18 | out_of_scope | 0.89015 | 8 | — | 200/out_of_scope |

Lỗi dịch vụ: 0/18 (tách khỏi trạng thái từ chối).

Công thức: answer rate = answered / phản hồi HTTP 200; false refusal = insufficient_evidence trên câu có căn cứ / 6; correct refusal = insufficient_evidence trên câu thiếu căn cứ / 6; out-of-scope accuracy = out_of_scope trên câu ngoài phạm vi / 6; citation structural validity = answered có tất cả nguồn hợp lệ / answered; claim support = nhận định được người duyệt xác nhận supported / toàn bộ nhận định được khẳng định, kể cả nhận định thiếu nguồn.

Các lỗi dịch vụ được báo riêng. Mẫu số 0 là N/A và không đạt gate. Nhận định chưa được người duyệt xác nhận không được tính là supported.

## Acceptance gates

Kết luận: PASS đối với ba gate định lượng đã định nghĩa trên bộ TEST này (citation structure 3/3, claim support được xác nhận 6/6 và correct refusal 6/6). Đây không phải nghiệm thu độc lập toàn bộ chất lượng câu trả lời.

Người dùng xác nhận đồng ý với 6/6 đối chiếu dẫn chứng có hỗ trợ AI trong `rag_eval_review.csv` ngày 04-12-2026. Đây là xác nhận kết quả đối chiếu, không phải đánh giá độc lập hoặc biên bản nghiệm thu. Answer correctness và semantic citation correctness chưa được xác nhận riêng, nên vẫn N/A.

TEST-01: gold chunk không có trong top-8. TEST-02 và TEST-04: gold chunk ở hạng 5 và 7, không vào bốn context được chọn. Không có bằng chứng ba câu bị threshold chặn.

Giới hạn: false refusal 3/6 (50%); candidate retrieval và context selection còn hạn chế; ngưỡng -1.0 theo quy tắc hòa điểm đã khóa; 18 câu test là mẫu nhỏ. Claim support 6/6 trên những nhận định đã trả lời không chứng minh độ chính xác tuyệt đối của hệ thống. Hạn chế này được người dùng chấp nhận cho BTL hiện tại; đóng evaluation, không tinh chỉnh theo test.
