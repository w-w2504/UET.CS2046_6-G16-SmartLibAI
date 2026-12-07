# Semantic Search

SmartLibAI tìm sách theo nhu cầu tiếng Việt trên snapshot 306 sách đủ điều kiện. Mỗi sách được biểu diễn bằng nhan đề, tác giả, thể loại, chủ đề và tóm tắt. Model đa ngữ `intfloat/multilingual-e5-small` tạo vector 384 chiều; FAISS `IndexFlatIP` tìm theo cosine trên vector chuẩn hóa. Toàn văn không tham gia similarity. BM25 trên cùng metadata là baseline. Weighted RRF gộp thứ hạng bằng `Σ w_m/(k+r_m)`; grid 45 cấu hình trên DEV chọn E5/BM25 0,5/0,5, k=60, depth=20 trước khi mở TEST.

DEV gồm 20 truy vấn và 609 nhãn cuối. TEST gồm 30 truy vấn, 889 cặp trong hợp top-20; 187 cặp được chấm chéo độc lập, đạt tối thiểu 20% từng query có ứng viên. AI hỗ trợ đề xuất từ metadata mù; người chấm chính ghi nhãn 0/1/2 (không phù hợp/liên quan một phần/phù hợp rõ). Ba bất đồng TEST-024 được giữ nhãn cuối 0 và có lý do trong workbook. Bằng chứng riêng về danh tính/thời điểm adjudicator chưa có, nên provenance chưa đầy đủ.

`nDCG@10 = DCG@10/IDCG@10`, với `DCG@10 = Σ(2^rel−1)/log2(rank+1)`; `P@5 = số nhãn ≥1 trong top 5 / 5`. Macro lấy trung bình đều, kể cả TEST-030 không có ứng viên. Kết quả:

**DEV**

| Phương pháp | nDCG@10 | P@5 |
|---|---:|---:|
| BM25 | 0.7949 | 0.4900 |
| E5 + FAISS | 0.8261 | 0.5300 |
| RRF P1 0,4/0,6 | 0.8101 | 0.5200 |
| RRF DEV 0,5/0,5 | 0.8438 | 0.5000 |

**TEST cuối**

| Phương pháp | nDCG@10 | P@5 |
|---|---:|---:|
| BM25 | 0.7542 | 0.3400 |
| E5 + FAISS | 0.8110 | 0.3933 |
| RRF 0,5/0,5 | 0.7953 | 0.3867 |

Trên TEST, E5 đạt nDCG 0.8110, cao hơn BM25 0.7542 và RRF 0.7953; P@5 cũng cao nhất (0.3933). Vì vậy giữ E5 + FAISS trong Search API. Quality gate nDCG của SPEC đạt về số liệu. Giới hạn: metadata không bao quát toàn văn; pool top-20 không chứng minh recall toàn corpus; nguồn adjudication riêng và phép đo N01 trên VM tham chiếu chưa hoàn chỉnh. Không suy phần trăm cải thiện bằng cách so trực tiếp điểm từ hai bộ query khác nhau.
