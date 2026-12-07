# Chất lượng Recommendation trên corpus 306 sách

**Nguồn:** PR #47, gồm xác minh P3 ở commit `18f0dfd`. Bằng chứng chi tiết và bundle P2 được giữ trong archive nội bộ `SmartLibAI-Final-Archive-20261207` dưới tên `recommendation-replay-p3.zip` và `recommendation-306-bundle-20261207.zip`. Liên hệ nhóm để xin quyền truy cập. Kết quả 3/14 hash của bản dựng local cũ dưới đây là lịch sử; đối chiếu snapshot P3 ở phần cuối báo cáo khớp 14/14 payload. Không suy từ đó ra nghiệm thu Recommendation chính thức.

Ngày lập: 07/12/2026. Đây là báo cáo **kỹ thuật có điều kiện** cho bản dựng
local `local-rag-scope10-rc1`; báo cáo C40 trên corpus 289 sách đã freeze trước
đó vẫn là hồ sơ riêng. Nhóm chưa cung cấp quyết định nghiệm thu báo cáo này.

## Nguồn và cách chấm

- Catalog: 306 sách, 306 tác phẩm, 306 sách đủ điều kiện. Vector sách E5
  `intfloat/multilingual-e5-small`, revision
  `fd1525a9fd15316a2d503bf26ab031a61d056e98`, 384 chiều, float32;
  scorer FAISS `IndexFlatIP`.
- 20 tình huống đã dùng trước đây, chia 8 dev và 12 test. Mỗi tình huống dùng
  pool hợp top-20 của E5/FAISS, TF-IDF và cùng thể loại; tổng 852 cặp
  `(scenario_id, work_id)`. Đây là đánh giá lặp lại trên corpus mới, không phải
  tập test độc lập mới.
- P02 xác nhận 802 nhãn kế thừa và chấm 50 cặp mới. Phiếu chấm chéo được cung
  cấp ghi `reviewer_id=P4`, `review_mode=ai_cross_review` cho 171 cặp. P02 phân
  xử 39 bất đồng: 18 theo P02, 18 theo P4, 3 chọn mức thứ ba. P02 thông báo P4
  đã xác nhận bản phân xử; chưa có chữ ký hoặc biên bản trực tiếp của P4. Nhãn
  có AI hỗ trợ, không được mô tả là hai lượt chấm người hoàn toàn độc lập.
- Nhãn 0: không phù hợp; 1: liên quan một phần; 2: phù hợp rõ. Precision@5 là
  số kết quả nhãn từ 1 trở lên chia 5. nDCG@5 dùng gain `2^label - 1`, chiết
  khấu `log2(rank + 1)` và IDCG từ toàn pool đã chấm. Bảng dưới là macro mean
  không trọng số, tính riêng từng split.

## Kết quả sau phân xử

| Split | Phương pháp | Precision@5 | nDCG@5 |
| --- | --- | ---: | ---: |
| Dev (8) | E5/FAISS | 0,900000 | 0,789700 |
| Dev (8) | TF-IDF | 0,850000 | 0,734102 |
| Dev (8) | Cùng thể loại | 0,650000 | 0,423289 |
| Test (12) | E5/FAISS | 0,916667 | 0,769123 |
| Test (12) | TF-IDF | 0,866667 | 0,765506 |
| Test (12) | Cùng thể loại | 0,683333 | 0,433431 |

Trên 12 tình huống test, E5 cao hơn TF-IDF **0,003617 nDCG@5** và cùng thể loại
**0,335692**. Điều kiện số học “E5 không thấp hơn baseline mạnh nhất”
**đạt trên bộ nhãn và snapshot đang xét**, với biên rất nhỏ so với TF-IDF.
So riêng từng tình huống với baseline tốt nhất của tình huống đó, E5 thắng 5,
thua 6, hòa 1; baseline chọn riêng từng case chỉ là cách đối chiếu, không phải
một phương pháp triển khai. Báo cáo này không đo Recall.

## Bằng chứng nguồn và giới hạn

Bản dựng lại ngày 07/12 giữ đúng 306 sách, 10 tác phẩm toàn văn, 94 mục đọc,
1.385 chunk và 10 index đoạn. Builder báo **3/14 payload** khớp byte với
release P4 tham chiếu; SQLite và 10 index đoạn khác hash. Vì thế chưa gọi bản
dựng này là release P4 trùng byte.

**Việc còn chờ P3 (phối hợp P4):** lấy đúng `catalog.sqlite`, 10 file
`chunks/*.faiss`, manifest/checksum và thông tin môi trường dựng của release P4;
so dữ liệu SQLite theo bảng/hàng và vector FAISS theo `book_id`/`row_id` với bản
dựng local. Xác nhận nguyên nhân của 11 hash lệch và bản snapshot dùng chung.
Repo hiện chỉ có checksum tham chiếu, chưa có các file release gốc để kiểm tra
nội dung từng byte. Không thay checksum hoặc hồ sơ đã freeze để hợp thức hóa
bản dựng; chỉ gọi trùng release khi 14/14 payload khớp hoặc có quyết định phát
hành bản mới với manifest/hash riêng.

Đối với **Recommendation**, đã so bản dựng trước và sau: `catalog.sqlite`,
`mapping.jsonl`, `books.faiss` cùng SHA-256; `scenarios.json`, `pool.jsonl`,
`rankings.jsonl`, mẫu chấm chéo và phiếu metadata cũng **khớp byte 8/8**.
Do đó 852 nhãn và 60 ranking đã lưu vẫn áp dụng cho phần gợi ý của bản dựng
mới; sai lệch index đoạn RAG không được dùng để suy ra chất lượng RAG.

Đã tính metric từ 852 nhãn sau phân xử và kiểm độc lập công thức cho **60/60**
danh sách. Hồ sơ nội bộ `conditional-evaluation-freeze-v3-20261207.json`
(SHA-256 `e76c42647e4dca6a126bf734458748207b5bb6f80a3224923a801a16826e312a`)
khóa 28 file gồm nhãn, phân xử, hai nguồn snapshot, rankings, code và bằng
chứng replay; đã đối chiếu 28/28 hash. Hồ sơ, nhãn, summary và evidence ở
`data/reports/recommendation-306-20261205/` và
`data/reports/recommendation-306-final-20261207/` được giữ nội bộ, ngoài Git
public; thành viên cần xin quyền truy cập để kiểm tra từng cặp.

Freeze này ghi rõ ngoại lệ review và thời gian trong CSV P02 chỉ chính xác đến
**ngày**. Nó không phải freeze format v2 của evaluator cũ, không tạo lượt test
chính thức mới trong ledger cũ và không tự chứng minh đạt protocol chấm độc
lập nguyên bản. Sáu seed/work dùng chung giữa dev và test; pool top-20 và 12
tình huống test không bao phủ mọi nhu cầu hay mọi tác phẩm liên quan. Nghiệm
thu báo cáo C40 mới cần quyết định của nhóm trên các giới hạn này.
## Xác minh kết quả trên snapshot P3

Đã phát lại phần Recommendation trên snapshot `local-rag-scope10-rc1` (P3) bằng evaluator hiện có và bộ scenario/ranking của Vân trong bundle P2. Đây là replay offline đã thực hiện; không tính lại đánh giá chất lượng trong lần cập nhật tài liệu này.

- SHA-256 manifest snapshot P3: `28388dc76381eb60c1c41ec7c6b1adc95df7bdf8e6127418982b31fdeb82c4ba`.
- SHA-256 bundle P2 `recommendation-306-bundle-20261207.zip`: `6c36d1d2aad8cd09879e734847411bb31d6480536c75b13892809b6b031b422d`.
- Đối chiếu snapshot P3 với `search-evaluation/snapshot_lock.json` (trong `baseline-HEAD-6fdbea4.zip`): **14/14 payload khớp SHA-256**, gồm manifest và toàn bộ payload được lock liệt kê.
- **60/60 ranking** tái lập khớp thứ tự work ID với ranking của Vân.
- **60/60 metric theo scenario** khớp P@5 và nDCG@5 với báo cáo thăm dò của Vân.

| Tập | Phương pháp | P@5 | nDCG@5 |
|---|---|---:|---:|
| DEV (8 scenario) | E5/FAISS | 0,900000 | 0,789700 |
| DEV (8 scenario) | TF-IDF | 0,850000 | 0,734102 |
| DEV (8 scenario) | Same Genre | 0,650000 | 0,423289 |
| TEST (12 scenario) | E5/FAISS | 0,916667 | 0,769123 |
| TEST (12 scenario) | TF-IDF | 0,866667 | 0,765506 |
| TEST (12 scenario) | Same Genre | 0,683333 | 0,433431 |

**Phương pháp:** evaluator Recommendation hiện có nạp snapshot P3 được chỉ định, dùng đúng 20 scenario (8 DEV/12 TEST) của bundle; tạo ba ranking E5/FAISS, TF-IDF và Same Genre; rồi so thứ tự work ID và metric từng scenario với artifact của Vân. Kiểm SHA-256 của 14 payload chỉ xác nhận tính toàn vẹn theo snapshot lock Search, không phải bước đánh giá chất lượng.

**Giới hạn:** 852 cặp nhãn gồm 802 nhãn đề xuất kế thừa chưa được xác nhận lại cho replay P3 và 50 nhãn bổ sung chưa có xác nhận người chấm độc lập cho lượt này. Conditional freeze trong bundle ghi `official_evaluator_freeze=false` và `official_metric_test_authorized=false`; do đó đây **chưa phải nghiệm thu chính thức** hay lượt test chính thức được cấp phép. Các scenario TEST đã được dùng trước đây; kết quả này **không phải một lượt TEST độc lập mới**. Kết luận chỉ xác minh phần Recommendation theo snapshot lock; không suy rộng sang chất lượng Reader/RAG. Không có cơ sở từ replay này để tuyên bố N01 đã đạt.
