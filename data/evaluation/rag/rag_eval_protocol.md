# Protocol đánh giá RAG · local-rag-scope10-rc1

## Trạng thái và nguồn cố định

Bộ dữ liệu gồm 30 câu, 12 dev (4 có căn cứ, 4 thiếu căn cứ, 4 ngoài phạm vi) và 18 test (6/6/6), bao phủ 10 `work_id` có toàn văn. Câu có căn cứ được gắn đoạn Reader, `paragraph_id`, `chapter_id`, `chunk_id`; đáp án chuẩn do người soạn từ SQLite, không lấy từ RAG. Danh sách câu và SHA-256 nằm trong `rag_eval_cases.jsonl` và `rag_eval_cases.sha256`. `rag_eval_dataset_review.md` là phiếu duyệt. Ngữ cảnh lấy từ `catalog.sqlite` bằng Python theo đoạn, không chuyển cả sách vào mô hình.

Người dùng/nhóm phải duyệt bộ câu hỏi, đáp án, căn cứ và nhãn trước phép đo. Sau duyệt, tạo `rag_eval_approval.json` với `decision="approved"`, `dataset_sha256`, `snapshot_id="local-rag-scope10-rc1"`, `approved_by`, `approved_at`. Mọi lệnh đo từ chối nếu thiếu khóa này hoặc SHA thay đổi. Ghi bất đồng và sửa dataset trước khi duyệt; sửa sau khi duyệt cần phiên bản dataset mới. Đây là cổng duyệt SPEC §15.2 và TEAM-04/05.

Kiểm tra nhãn trước duyệt gồm đối chiếu paragraph/chunk với Reader, đếm cụm từ trên toàn văn và truy hồi E5/FAISS trong đúng sách ở `rag_label_audit.md`. Dùng `.venv` native đã build scope10 và E5 đúng revision trong cache có sẵn; không rebuild model, vector, chỉ mục hoặc snapshot. Đây là kiểm tra nhãn trước đo, không phải kết quả dev/test chính thức.

## Ngữ nghĩa ngưỡng hiện hành

Manifest RC1 có `thresholds.rag=null`. Trong preview local core, `null` cho phép chuyển top hit sang context. `rank_chunks` dùng FAISS `IndexFlatIP` trên vector E5 chuẩn hóa L2, trong đúng chỉ mục sách, lọc chương nếu có, sắp giảm score và hòa theo row ID, lấy tối đa 8. `rag_qa._prepare` so **top-1 raw inner product** với `rag_threshold`; nếu thấp hơn thì `insufficient_evidence`, nếu bằng hoặc cao hơn thì khử trùng hash và gửi tối đa 4 chunk. Ngưỡng không áp riêng lên từng chunk, không kết hợp lexical score, và không đảm bảo Gemini sẽ trả lời. Luồng tóm tắt một chương dùng `chapter_overview` lấy đoạn trải đều và không qua kiểm tra ngưỡng này; dataset hiện tại không chứa câu kiểu đó. Tác giả/mô tả dùng citation metadata và không qua retrieval. Câu ngoài phạm vi bị chặn trước retrieval nếu là tóm tắt toàn sách hoặc so sánh hai tác phẩm; các trường hợp mơ hồ khác có thể do Gemini từ chối.

## Chọn ngưỡng chỉ trên dev

Ứng viên khóa trước đo: `[-1, 0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1]`. Chạy E5 và FAISS đúng code hiện có trên 12 dev, cache từng câu. Với mỗi ứng viên: `grounded_pass` = số câu có căn cứ có top-1 ≥ ngưỡng; `insufficient_blocked` = số câu thiếu căn cứ không có hit hoặc top-1 < ngưỡng; `balanced_proxy` = trung bình hai tỷ lệ (mỗi mẫu số 4). Đồng thời ghi số câu có gold chunk trong 4 context được chọn. Chọn `balanced_proxy` cao nhất, hòa theo số gold-in-context-pass, rồi ít câu có căn cứ bị chặn hơn, rồi ngưỡng thấp hơn. Đây là proxy của **cổng retrieval**, không phải tỷ lệ Gemini từ chối đúng. `rag_threshold_sweep.csv` và `rag_threshold_lock.json` khóa kết quả cùng SHA dataset và dev retrieval. Không xem test để chọn ngưỡng, không gọi Gemini cho từng ngưỡng.

Sau khóa ngưỡng, chạy live dev một lần ở stack thử nghiệm riêng có manifest `thresholds.rag` đúng giá trị đã chọn. Nếu thấy lỗi kỹ thuật, sửa stack thử nghiệm rồi resume; nếu muốn đổi quy tắc/ngưỡng, tạo quyết định dev mới trước khi mở test. Runner từ chối live nếu manifest stack không khớp. Không chỉnh RC1, corpus, embedding, Search hoặc Recommendation. Trước test, đóng băng quyết định dev, stack và dataset. Test chỉ chạy một lần theo ngưỡng đó, có cache/resume cho kết quả HTTP 200 hợp lệ.

## Đánh giá test

Retrieval: đúng `book_id`, phạm vi chương, top-8/chunk được chọn, điểm top-1, số hit vượt ngưỡng, gold chunk trong top-8 và trong context. Cần phân biệt không có gold chunk với có chunk nhưng Gemini không dùng.

Live: lưu status/answer/citations theo từng câu và lỗi HTTP riêng. 429, quota 503 và timeout 504 được retry hữu hạn theo `Retry-After`/tốc độ tối thiểu; `invalid_generation` và lỗi khác được ghi lỗi kỹ thuật, không tính là từ chối đúng. API key chỉ ở server; runner chỉ gửi localhost và không đọc/log key. Tốc độ mặc định ≥13 giây giữa hai request, phù hợp giới hạn 5 lượt/phút cho một IP; kiểm tra quota thực trên stack trước khi chạy.

Kiểm tra cấu trúc citation độc lập: nhãn, marker, snapshot, book, chunk, chapter, paragraph range, offsets và quote bằng lát cắt Reader. Metadata citation dùng `source_id` approved và quote từ trường authors/summary của đúng ấn bản; không đòi `chapter_id` hay offsets cho loại này. Cấu trúc đúng không chứng minh nhận định được hỗ trợ.

Review sheet tách từng câu/nhận định có đáp án, ghi expected, actual, nhãn nguồn và quote. Máy đánh dấu sơ bộ `uncertain`; người duyệt điền `human_status` (`supported`/`unsupported`), lý do, ID và thời điểm. Review chéo ít nhất 20% và ghi bất đồng theo TEAM-05. Không ghi AI review là human review.

Người duyệt điền thêm `human_answer_correctness` (`correct`/`partial`/`incorrect`) cho câu trả lời và `human_citation_semantics` (`correct`/`incorrect`) cho từng nhận định. Cả hai metric để `N/A` đến khi đủ xác nhận. `human_status` cho nhận định đánh giá groundedness; citation đúng cấu trúc vẫn có thể sai ngữ nghĩa.

Các tỷ lệ và mẫu số:

| Metric | Công thức | Gate |
| --- | --- | --- |
| Citation structural validity | answered có mọi citation hợp lệ / answered | 100% |
| Claim support | nhận định được người duyệt xác nhận supported / mọi nhận định được khẳng định, kể cả thiếu citation | ≥90% |
| Answer correctness | câu answered được người duyệt đánh dấu correct / mọi câu answered | báo cáo |
| Semantic citation correctness | nhận định có dẫn chứng đúng ngữ nghĩa theo người duyệt / mọi nhận định được khẳng định | báo cáo |
| Correct insufficient refusal | `insufficient_evidence` trên câu thiếu căn cứ / 6 | ≥90% |
| False refusal | `insufficient_evidence` trên câu có căn cứ / 6 | báo cáo |
| Answer rate | answered / phản hồi HTTP 200 | báo cáo |
| Out-of-scope accuracy | `out_of_scope` trên câu ngoài phạm vi / 6 | báo cáo riêng |

Mẫu số 0 là `N/A`, không phải 100%, và không đạt gate. Lỗi dịch vụ có dòng riêng, không được tính như từ chối nghiệp vụ. Answer correctness do người duyệt so với đáp án chuẩn; `expected_behavior` và status chỉ là một phần. Báo cáo nêu kích thước mẫu nhỏ, không suy rộng toàn thư viện. Nếu test không đạt, quay lại dev và dùng test độc lập mới theo SPEC; không chỉnh ngưỡng hoặc dataset theo kết quả test để ép PASS.

## Lệnh dự kiến sau cổng duyệt

Từ gốc worktree, dùng Python có dependency của API/pipeline:

```powershell
$env:PYTHONPATH = 'api;pipeline'
python api/scripts/evaluate_rag.py validate
# Sau khi đã có rag_eval_approval.json:
python api/scripts/evaluate_rag.py retrieval --split dev --model-root <model-root>
python api/scripts/evaluate_rag.py sweep
# Khởi động stack thử nghiệm riêng với manifest ngưỡng đã khóa; kiểm tra quota.
python api/scripts/evaluate_rag.py live --split dev --stack-manifest <isolated-manifest>
python api/scripts/evaluate_rag.py retrieval --split test --model-root <model-root>
python api/scripts/evaluate_rag.py live --split test --stack-manifest <isolated-manifest>
python api/scripts/evaluate_rag.py report
```

Không chạy các lệnh đo trên cho đến khi người dùng xác nhận dataset.
