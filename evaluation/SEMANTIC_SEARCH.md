# Đánh giá Semantic Search SmartLibAI

**Nguồn:** kết quả đã merge trong PR #46. Bằng chứng chi tiết, verifier và protocol gốc được giữ trong archive nội bộ `SmartLibAI-Final-Archive-20261207/baseline-HEAD-6fdbea4.zip`, với đường dẫn gốc `search-evaluation/`. Công cụ và dữ liệu C30/C39 lịch sử còn có trong `evaluation-evidence-4da9a0e.zip` theo đường dẫn gốc. Liên hệ nhóm để xin quyền truy cập; giải nén baseline tại root checkout cô lập của commit `6fdbea4` để chạy lại `search-evaluation/verify_frozen_metrics.py --release`. Snapshot và model cache được cấp riêng theo quyền dữ liệu. Đây là khả năng replay nội bộ, không phải tái lập công khai từ riêng GitHub.

**Trạng thái:** đánh giá định lượng DEV và TEST hoàn thành; nhãn TEST hợp lệ 889/889 và có chấm chéo 187 cặp. Workbook chấm chính DEV đã khớp SHA-256 và tái import; người chịu trách nhiệm đã xác nhận bổ sung TEST-024 với thời điểm tiếp nhận thực tế. Mức xác minh là **FINAL METRICS — SUPPLEMENTAL ADJUDICATION CONFIRMED**; thời điểm adjudication ban đầu không có bằng chứng riêng. Không tuyên bố nghiệm thu N01.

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

## 6. Lựa chọn kiến trúc sau TEST v2

Sau TEST v2, bản triển khai thời điểm đó giữ E5 + FAISS vì RRF đạt nDCG thấp hơn trên TEST. Bản phát hành hiện tại chọn hybrid RRF 50/50 trong Search API. Trạng thái `weak_match` tiếp tục dùng ngưỡng cosine của E5. [Kết quả TEST v3](#17-kết-quả-trên-test-cân-bằng-v3)

## 7. Dataset 306 sách

Snapshot `local-rag-scope10-rc1`, manifest SHA-256 `28388dc76381eb60c1c41ec7c6b1adc95df7bdf8e6127418982b31fdeb82c4ba`: 306 sách đủ điều kiện, 306 embedding; 10 tác phẩm có toàn văn nhưng toàn văn không tham gia Search. Không thay snapshot, model, embedding hoặc dữ liệu.

## 8. Thiết kế DEV/TEST

DEV có 20 câu, 609 cặp; TEST v2 có 30 câu gồm 15 descriptive, 9 short, 6 filtered và 889 cặp trong hợp top-20. TEST v2 SHA-256 `0af1990dbc7148477fe17e22eb6ba8a2510ab66fd9224298b5a709791592b5b8`. TEST-030 không có ứng viên sau filter, vẫn tính điểm 0 trong macro. Không so trực tiếp điểm giữa hai bộ query khác nhau để tuyên bố phần trăm cải thiện thuật toán.

## 9. Relevance annotation và chấm chéo

Rubric: 0 không đáp ứng, 1 liên quan một phần thực sự, 2 đáp ứng trực tiếp. AI đề xuất nhãn từ metadata mù; người chấm chính rà soát và ghi nhãn cuối. TEST có 807 nhãn 0, 42 nhãn 1, 40 nhãn 2. Workbook nguồn ghi người chấm chính và người chấm chéo độc lập trên đúng 187 cặp, đạt ≥20% từng query có ứng viên. Ba bất đồng ở TEST-024 (*Hỏi đáp về một số di tích...*, *Tháp cổ Việt Nam*, *Hà Nội 36 phố phường*) có nhãn chính 0, nhãn chéo 1 và nhãn cuối 0 với lý do rằng truy vấn tìm đúng đầu sách *Cơ sở văn hóa Việt Nam*. Người chịu trách nhiệm chốt nhãn Hoàng Kim Ngân xác nhận bổ sung trực tiếp lúc `2026-12-07T12:04:14+07:00` rằng cả ba cặp giữ nhãn cuối 0 (chính 0, chéo 1): truy vấn tìm đúng đầu sách *Cơ sở văn hóa Việt Nam*, vốn có trong pool với nhãn 2. Bản ghi `test024_adjudication_supplement.json` lưu nguồn xác nhận; thời điểm adjudication ban đầu vẫn không được suy diễn. Workbook chấm chính DEV gốc có SHA-256 `c0bbacb7f1fd794c755a1be45d5382981d3d551159b5acc7b8d7f6c2ea1188a9`; tái import 609 cặp khớp chính xác artifact lịch sử. Workbook chấm chéo DEV hiện có khớp nội dung 128 nhãn nhưng khác checksum nguồn lịch sử.

## 10. Metric

`DCG@10 = Σ_(i=1..10)(2^rel_i−1)/log2(i+1)`; `nDCG@10 = DCG@10/IDCG@10`, ideal từ các sách đã chấm trong pool; bằng 0 nếu pool không có sách relevant. `P@5 = số sách nhãn ≥1 trong top 5 / 5`. Macro trung bình đều trên tất cả query. Sách ngoài pool chưa có nhãn không được mặc định là không liên quan.

## 11. Kết quả DEV

| Phương pháp | nDCG@10 | P@5 |
|---|---:|---:|
| BM25 | 0.7949 | 0.4900 |
| E5 + FAISS | 0.8261 | 0.5300 |
| RRF P1 0,4/0,6 | 0.8101 | 0.5200 |
| RRF DEV 0,5/0,5 | 0.8438 | 0.5000 |

Đây là kết quả trên cùng 20 câu DEV. RRF grid đạt nDCG cao nhất nhưng P@5 thấp hơn E5. Workbook chấm chính DEV đã tái import đúng 609/609 cặp. Từ artifact chấm chính, chấm chéo và 8 quyết định adjudication, bộ nhãn cuối được tái lập byte-identical (SHA-256 `c250fe4e8f90ab15b80982d1c99b0fd5eb87aab2824458eb4e0101d40bd05e94`).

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

SPEC N01 yêu cầu P95 Search ≤2 giây và Recommendation ≤1 giây trên VM CPU 4 lõi/RAM 8 GB, 300 sách, 5 phiên, 10 warm-up và 100 request đo cả API, tắt cache kết quả. PR #32 từng đo Search trên Ubuntu WSL2 với snapshot r8 289 sách: P95 295,9/307,5/347,6 ms, mỗi lượt 0/100 lỗi. Số liệu lịch sử này không thay thế phép đo Scope10.

Đã đo lại qua HTTPS Caddy → FastAPI trên Docker Desktop Linux/WSL2, snapshot `local-rag-scope10-rc1` (306 sách; manifest SHA-256 `28388dc76381eb60c1c41ec7c6b1adc95df7bdf8e6127418982b31fdeb82c4ba`). Host có 8 logical CPU; Docker VM có khoảng 3,70 GiB RAM; container không đặt giới hạn CPU/RAM riêng. Mỗi endpoint có 10 warm-up thành công, sau đó 100 request qua 5 phiên HTTP giữ kết nối. Search dùng 30 query TEST đã khóa lặp theo thứ tự; Recommendation xoay vòng 10 seed book hợp lệ. Không có result cache được cấu hình. Raw latency và mọi HTTP status ở `n01_local_docker_latency.csv`.

| Endpoint | P50 | P95 | P99 | Lỗi | Throughput | So ngưỡng local |
|---|---:|---:|---:|---:|---:|---|
| Search | 502,3 ms | 939,6 ms | 2411,9 ms | 0/100 | 8,23 req/s | Dưới 2 s |
| Recommendation | 844,0 ms | 3293,4 ms | 4382,9 ms | 0/100 | 4,34 req/s | Vượt 1 s |

Đây là benchmark **local**, khác VM tham chiếu và 300 sách của SPEC. Search đạt ngưỡng local; Recommendation không đạt ngưỡng local. **N01 chính thức chưa được nghiệm thu.** Lượt thử Windows in-process trước đó thất bại nên không dùng làm kết quả hiệu năng.

## 16. Kết luận, giới hạn và hướng phát triển

Trong TEST v2, nDCG@10 của E5 đạt 0,8110 so với 0,7542 của BM25. Adjudication TEST-024 có xác nhận bổ sung của người chịu trách nhiệm. Workbook chấm chính DEV khớp checksum, còn bản chấm chéo DEV khớp nội dung và có checksum khác bản lưu lịch sử. Benchmark địa phương ở mục 15 áp dụng cho bản E5 thời điểm đó. N01 của bản hybrid cần được đo trên VM tham chiếu.

## 17. Kết quả trên TEST cân bằng v3

Bộ v3 gồm 15 câu mô tả nhu cầu và 15 câu tìm nhan đề trên cùng snapshot Scope10. Mỗi nhóm có 3 câu có bộ lọc. Nhánh hybrid dùng RRF với trọng số 0,5 cho E5 và BM25, hằng số 60 và top 20 từ mỗi phương pháp. [Truy vấn và quy trình chấm v3](search/README.md)

### Điểm xếp hạng trên thang 100

Điểm trên thang 100 bằng `nDCG@10 × 100` trên toàn bộ 30 truy vấn TEST v3. Bảng ghi nguồn chấm cho từng phương pháp.

| Phương pháp | nDCG@10 | Điểm / 100 |
| --- | ---: | ---: | --- |
| Hybrid RRF 50/50 | **0,8997** | **89,97** |
| BM25 | 0,8619 | 86,19 |  
| E5 + FAISS | 0,8548 | 85,48 | 

Người chấm cũng ghi nhận nDCG@10 của Hybrid ở nhóm 15 câu mô tả nhu cầu là **0,8995**. Phiếu chấm tay và điểm theo từng truy vấn đã thất lạc. Việc tính lại từ nhãn gốc hoặc so sánh trực tiếp ba phương pháp cần một bộ nhãn chung và điểm từng truy vấn.

### Chỉ số chi tiết

Bảng sau và thống kê thắng, hòa, thua 

| Chỉ số | E5 + FAISS | BM25 | Hybrid RRF |
| --- | ---: | ---: | ---: |
| nDCG@10 · Mô tả nhu cầu (15 câu) | 0,8009 | **0,8530** | 0,8395 |
| nDCG@10 · Tìm nhan đề (15 câu) | **0,9087** | 0,8708 | 0,9000 |
| nDCG@10 · Toàn bộ (30 câu) | 0,8548 | 0,8619 | **0,8697** |
| P@5 · Toàn bộ (30 câu) | 0,2800 | 0,2667 | **0,2867** |
| Hit@1 · Tìm nhan đề | **13/15** | 12/15 | **13/15** |

So với E5, RRF thắng 8 câu, hòa 18 câu và thua 4 câu theo nDCG@10. Nếu chỉ tính kết quả có nhãn 2 là phù hợp, nDCG@10 toàn bộ lần lượt là 0,8662 cho E5, 0,9149 cho BM25 và 0,8921 cho RRF. Thứ hạng tổng thể phụ thuộc vào cách tính các kết quả phù hợp một phần.

**Trạng thái chấm tạm bằng AI.** Trong 900 cặp, có 837 nhãn 0, 33 nhãn 1 và 30 nhãn 2. Bộ v3 đang chờ người chấm xác nhận nhãn và đối chiếu 193 cặp chấm chéo theo SPEC. Nhãn AI, điểm từng câu và số liệu tổng hợp được lưu trong `data/reports/search-evaluation/balanced-v3/ai-provisional/`.

API hybrid đã được thử với cả 20 câu DEV và 30 câu TEST v3. Top 3 của 30 câu TEST v3 khớp bảng thứ hạng đã khóa trong lần chấm tạm.
