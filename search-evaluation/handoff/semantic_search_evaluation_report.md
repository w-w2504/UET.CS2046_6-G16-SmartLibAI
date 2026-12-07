# Đánh giá Semantic Search SmartLibAI

**Trạng thái:** đánh giá định lượng DEV và TEST hoàn thành; nhãn TEST hợp lệ 889/889 và có chấm chéo 187 cặp. Nguồn gốc người quyết định adjudication chưa có danh tính/thời điểm riêng, vì vậy mức xác minh là **FINAL METRICS — PARTIAL ADJUDICATION PROVENANCE**. Không tuyên bố nghiệm thu N01.

## 1. Bài toán Semantic Search

Người đọc hỏi bằng tiếng Việt, có thể mô tả nhu cầu thay vì gõ đúng tên sách. Search cần đưa sách đáp ứng nhu cầu lên đầu trong 306 sách đủ điều kiện của snapshot cố định.

## 2. BM25 baseline

BM25 là bộ xếp hạng từ vựng, áp dụng trên cùng văn bản biểu diễn sách với E5, với k1=1,5 và b=0,75 theo protocol. Phương pháp này mạnh khi truy vấn chứa tên riêng hoặc thuật ngữ chính xác và là baseline của SPEC.

## 3. Model E5 và biểu diễn sách

`intfloat/multilingual-e5-small`, revision `fd1525a9fd15316a2d503bf26ab031a61d056e98`, tạo embedding 384 chiều. Biểu diễn sách gồm nhan đề, tác giả, thể loại, chủ đề và tóm tắt. Truy vấn/sách dùng tiền tố `query:`/`passage:`. Search không tính similarity từ toàn văn.

## 4. FAISS và similarity

306 vector chuẩn hóa L2 được lưu trong FAISS `IndexFlatIP`; inner product trên vector chuẩn hóa tương ứng cosine similarity. Filters được áp dụng trước xếp hạng, tie theo `book_id` tăng dần.

## 5. Weighted RRF

RRF gộp hai thứ hạng bằng `w_E5/(k+r_E5) + w_BM25/(k+r_BM25)`, sách vắng mặt trong một danh sách có đóng góp bằng 0. P1 của Trang dùng trọng số 0,4/0,6, k=60; grid DEV thử 45 cấu hình và chọn 0,5/0,5, k=60, depth=20. Tất cả khóa trước TEST; không chọn lại tham số từ TEST.

## 6. Kiến trúc được chọn

Giữ **E5 + FAISS** trong Search API. RRF có nDCG DEV cao hơn nhưng thấp hơn E5 trên TEST và không chứng minh lợi thế đủ rõ để tăng độ phức tạp. Không đổi contract API, `weak_match` vẫn dựa trên cosine E5; không dùng điểm RRF với ngưỡng cosine.

## 7. Dataset 306 sách

Snapshot `local-rag-scope10-rc1`, manifest SHA-256 `28388dc76381eb60c1c41ec7c6b1adc95df7bdf8e6127418982b31fdeb82c4ba`: 306 sách đủ điều kiện, 306 embedding; 10 tác phẩm có toàn văn nhưng toàn văn không tham gia Search. Không thay snapshot, model, embedding hoặc dữ liệu.

## 8. Thiết kế DEV/TEST

DEV có 20 câu, 609 cặp; TEST v2 có 30 câu gồm 15 descriptive, 9 short, 6 filtered và 889 cặp trong hợp top-20. TEST v2 SHA-256 `0af1990dbc7148477fe17e22eb6ba8a2510ab66fd9224298b5a709791592b5b8`. TEST-030 không có ứng viên sau filter, vẫn tính điểm 0 trong macro. Không so trực tiếp điểm giữa hai bộ query khác nhau để tuyên bố phần trăm cải thiện thuật toán.

## 9. Relevance annotation và chấm chéo

Rubric: 0 không đáp ứng, 1 liên quan một phần thực sự, 2 đáp ứng trực tiếp. AI đề xuất nhãn từ metadata mù; người chấm chính rà soát và ghi nhãn cuối. TEST có 807 nhãn 0, 42 nhãn 1, 40 nhãn 2. Workbook nguồn ghi người chấm chính và người chấm chéo độc lập trên đúng 187 cặp, đạt ≥20% từng query có ứng viên. Ba bất đồng ở TEST-024 (*Hỏi đáp về một số di tích...*, *Tháp cổ Việt Nam*, *Hà Nội 36 phố phường*) có nhãn chính 0, nhãn chéo 1 và nhãn cuối 0 với lý do rằng truy vấn tìm đúng đầu sách *Cơ sở văn hóa Việt Nam*. Workbook/script không ghi riêng adjudicator ID hoặc thời điểm adjudication; không suy diễn từ tên người chấm chính. Nguồn workbook chấm chính gốc DEV đúng hash vẫn chưa được xác minh.

## 10. Metric

`DCG@10 = Σ_(i=1..10)(2^rel_i−1)/log2(i+1)`; `nDCG@10 = DCG@10/IDCG@10`, ideal từ các sách đã chấm trong pool; bằng 0 nếu pool không có sách relevant. `P@5 = số sách nhãn ≥1 trong top 5 / 5`. Macro trung bình đều trên tất cả query. Sách ngoài pool chưa có nhãn không được mặc định là không liên quan.

## 11. Kết quả DEV

| Phương pháp | nDCG@10 | P@5 |
|---|---:|---:|
| BM25 | 0.7949 | 0.4900 |
| E5 + FAISS | 0.8261 | 0.5300 |
| RRF P1 0,4/0,6 | 0.8101 | 0.5200 |
| RRF DEV 0,5/0,5 | 0.8438 | 0.5000 |

Đây là kết quả trên cùng 20 câu DEV. RRF grid đạt nDCG cao nhất nhưng P@5 thấp hơn E5. Kết quả DEV có giới hạn nguồn workbook chấm chính đúng checksum.

## 12. Tối ưu tham số

E5 weight 0,1–0,9 bước 0,1; BM25 weight bằng 1 trừ E5; k thuộc 10, 20, 40, 60, 100; depth 20. Quy tắc xác lập trước: nDCG cao nhất, rồi P@5, rồi gần k=60/trọng số cân bằng. Cả 45 cấu hình nằm trong `dev_rrf_grid.csv`. Cấu hình thắng 0,5/0,5/k60 đạt nDCG 0.8438, P@5 0.5000 trên DEV.

## 13. Kết quả TEST cuối

| Phương pháp | nDCG@10 | P@5 |
|---|---:|---:|
| BM25 | 0.7542 | 0.3400 |
| E5 + FAISS | 0.8110 | 0.3933 |
| RRF 0,5/0,5 | 0.7953 | 0.3867 |

| Nhóm TEST | BM25 nDCG | BM25 P@5 | E5 nDCG | E5 P@5 | RRF nDCG | RRF P@5 |
|---|---:|---:|---:|---:|---:|---:|
| descriptive | 0.8538 | 0.3600 | 0.9041 | 0.4933 | 0.8869 | 0.4133 |
| short | 0.6197 | 0.1556 | 0.7625 | 0.2222 | 0.6930 | 0.2222 |
| filtered | 0.7068 | 0.5667 | 0.6509 | 0.4000 | 0.7195 | 0.5667 |

E5 hơn BM25 +0.0568 điểm (+7.5%) nDCG và +0.0533 điểm (+15.7%) P@5. RRF hơn BM25 +0.0411 điểm (+5.4%) nDCG nhưng thấp hơn E5 0.0157 điểm. Win/tie/loss nDCG: E5 so BM25 10/14/6, RRF so BM25 11/15/4, RRF so E5 7/14/9. Theo P@5: lần lượt 10/16/4, 8/21/1, 4/21/5. Điểm từng query ở `test_final_metrics_by_query.csv`.

Không có ứng viên: TEST-030. Không có sách relevant trong pool: TEST-021, TEST-023 và TEST-030. Sau rà soát người, 9 cặp khác nhãn AI đề xuất. So với metric AI provisional, nDCG BM25/E5/RRF thay đổi lần lượt -0.0021/-0.0121/-0.0096. Ba bất đồng TEST-024 giữ nhãn 0 vốn trùng nhãn AI, nên không tự tạo thay đổi metric.

## 14. Phân tích thành công và thất bại

E5 mạnh nhất ở descriptive (nDCG 0.9041) và short (0.7625). Ở filtered, RRF đạt 0.7195, cao hơn E5 0.6509, nhưng nhóm này chỉ có 6 query và không đảo chiều kết luận macro. TEST-030 là trường hợp không có ứng viên sau filter, không phải lỗi ranking. Khi sách liên quan có trong pool nhưng ngoài top-10, đó là vấn đề thứ tự xếp hạng; sách ngoài hợp top-20 chưa được chấm nên không thể khẳng định recall toàn corpus. Metadata/summary có thể không nêu hết nội dung sách.

## 15. Hiệu năng

Chưa đo P50/P95 Search API sau warm-up trên VM tham chiếu theo N01 (300 sách, 5 phiên đồng thời, 100 request sau 10 lượt warm-up). Không tuyên bố đạt N01.

## 16. Kết luận, giới hạn và hướng phát triển

Theo SPEC, nDCG@10 TEST của E5 (0.8110) không thấp hơn baseline BM25 (0.7542); quality gate **đạt về số liệu**. Mức nghiệm thu chứng cứ vẫn có giới hạn vì chưa xác minh riêng danh tính/thời điểm adjudicator của ba bất đồng và nguồn workbook gốc DEV. Giữ E5 hiện tại, không tích hợp RRF. Bước còn lại là bổ sung chứng cứ adjudication nếu nhóm có, đo N01 trên VM tham chiếu.
