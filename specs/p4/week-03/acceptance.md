# P4 — Nghiệm thu tuần 3

Cập nhật 30/11/2026. C42 đạt phạm vi hai tác phẩm thật trên localhost tại Việt Nam. C38 đạt kỹ thuật với bộ ứng viên 289 sách. C46 đã dựng lại và kiểm trên nền `develop` mới `f973420` bằng Docker Linux cục bộ.

| Task / SPEC | Đầu vào và phần đã đạt | Chưa đạt hoặc chưa kiểm |
| --- | --- | --- |
| C38 — 3.1–3.2, 9.3, 10.1–10.4, 14.2/14.6, N04/N06/N08 | P3 `a0666cc`: 32 tệp/4 nhóm khớp hash; bundle 289×384 float32/L2. Index mới nạp đúng 289 vector, 289 self-query top 1; ba query thật khớp NumPy toàn bộ thứ tự. API 289 sách/17 query, lõi C13 với 1/2/3 seed đạt. Bộ 150 cũ giữ hash/nạp được | Pending giữ nguyên, ngưỡng 0.75 chưa hiệu chỉnh; chưa thay C39/C40 đo AI hoặc chốt corpus/quyền public C37/C45. Chưa có xác nhận P1/P2 tích hợp |
| C42 — 3.1, 7.2, 9.2–9.4, 12.4, 13.4–13.6, N05/N07, E2E-09 | Batch riêng sau rà nguồn/quyền; P3 giữ pending. ICU 79.1/CLDR 49.0, giữ ID. API đủ 2 sách/28 chương/4.301 đoạn đúng text/hash/offset. Chín nhóm kiểm Edge đạt, gồm lỗi tiêm có nhãn | Chỉ localhost Việt Nam; chưa thay corpus 20 toàn văn C41 hoặc QA/citation tuần 4, chưa có xác nhận P2 tích hợp |
| C46 — 2.1, 14.3–14.6, N03/N06–N08 | Docker Desktop WSL2 trên ổ D. Build sạch lại API/web từ `f973420`. HTTPS/SPA, Reader, Search E5 và Recommendation đạt. Khôi phục Reader ở volume riêng, kiểm SHA-256, từ chối hash sai và phục vụ lại khi nạp bản đúng. 245 test Linux đạt | GCP/DNS, nhật ký vận hành ở môi trường đích, kích hoạt hoặc rollback snapshot phát hành và số đo máy tham chiếu thuộc đợt deploy cuối |

## Kiểm chứng đã chạy

### C38 — Search demo r8

Đối chiếu 122 sách còn `pending`, duyệt 119 cho demo nội bộ, sửa mô tả của 63 sách và thay nguồn cho 64 sách. Search có 286/289 sách `approved` về dữ kiện thư mục và mô tả. Ba hồ sơ còn pending cần xác minh tên tác giả hoặc ấn bản.

Gói `data/demo/search/r8/` gồm batch Search, bundle E5, index và snapshot kèm SHA-256. Bản bàn giao bỏ trường người duyệt nội bộ và giữ byte vector r8. SQLite nạp 289 sách, 0 cách ly, qua kiểm toàn vẹn và khóa ngoại. FAISS đạt 289/289 đối chiếu top 5 NumPy. Bản local r8 kiểm API chi tiết 266 sách được duyệt qua các lượt và 3 truy vấn ngữ nghĩa. Với bản bàn giao, kiểm lại 13 SHA-256 và API danh sách, bộ lọc, 3 chi tiết sách cùng 3 truy vấn E5 đều đạt. Trạng thái nghiệm thu ở phạm vi ứng viên demo theo SPEC 3.1–3.2 và 9.3. C37/C45 và chất lượng AI C39/C40 có tiêu chí riêng.

Ngày 30/11 đã cập nhật báo cáo [PR #22](https://github.com/w-w2504/UET.CS2046_6-G16-SmartLibAI/pull/22) trên Coreach bằng kết quả Docker Linux của C46, rồi tải lại xác minh C38 Done trong phạm vi demo nội bộ. Ba hồ sơ pending giữ trạng thái nguồn và bị loại khỏi Search/Recommendation.

### Kiểm hồi quy và bản bàn giao đầu tuần

142 test sau tích hợp develop/P3 đạt, gồm catalog/Reader/ICU/classroom Search/health/C11/index/refresh/handoff. Sau adapter Reader, 73 test liên quan đạt. Một cảnh báo deprecation Starlette/httpx, không có test lỗi.

```powershell
.\.venv\Scripts\python.exe -B -m pytest api/tests/test_catalog_reader.py api/tests/test_catalog_icu.py api/tests/test_classroom_search.py api/tests/test_health.py pipeline/tests/test_c11_bundle.py pipeline/tests/test_book_index.py pipeline/tests/test_index_refresh.py pipeline/tests/test_p3_handoff.py -q -p no:cacheprovider
.\.venv\Scripts\python.exe -B -m pytest api/tests/test_catalog_reader.py api/tests/test_catalog_icu.py pipeline/tests/test_content_review.py pipeline/tests/test_p3_handoff.py -q -p no:cacheprovider
.\.venv\Scripts\python.exe -B pipeline/scripts/verify_p4_week3.py --component all
```

Bộ kiểm sản phẩm đạt cả ở repo và bản xuất Git `df4e5cb`: hash 13 tệp mỗi thành phần, nạp 289 vector và Reader hai tác phẩm. Lượt này mô phỏng nhận checkout dùng venv Windows. Các lượt Edge/API dùng FastAPI/SQLite thật; chỉ ca mất mạng/trì hoãn request được tiêm lỗi.

### C46 — Docker Linux ngày 25/11

Build `--no-cache` từ bản xuất `6db6b3f` với các sửa đổi Docker/Caddy. Reader C41 qua HTTPS trả 20 tác phẩm, 1.020 mục lục và 38 chương kiểm hash/offset. Một lượt trên bind mount Windows gặp 504 và gọi lại thành công. Lượt đầy đủ trên volume Linux đạt. Bản manifest sai hash trả 503. Bản phục hồi đúng phục vụ Reader qua cùng proxy. Search r8 với E5 offline trả top 3, Recommend/Similar khớp top 5 và cả 6 lượt dùng seed pending trả 422. `rag_ready=false`.

### C46 — Kiểm lại ngày 30/11 trên develop mới

Chạy `docker compose config --quiet`, `docker compose build --no-cache api web` và `docker compose up -d --no-build caddy` từ bản xuất Git `f973420` với cấu hình C46. Xác minh HTTPS loopback, API nội bộ, web-dist thay index cũ, thư mục control ghi được và dữ liệu/model chỉ đọc. Reader C41 khớp thứ tự 20 tác phẩm và 1.020 mục lục, kiểm hash và offset 38 chương. Bản khôi phục đạt, hash sai trả 503. Search r8 và Recommendation đạt qua proxy với E5 offline trên 286 sách đủ điều kiện. Chạy bảy tệp pytest về Catalog/Reader/ICU/Search/Recommendation/health trong image, không mạng, **245 passed**.

## Bàn giao

C38 tại `data/archive/demo/search/initial-289/` (`b944395`); C42 tại `data/archive/input/reader/reviewed-two/` (`7b8ff16`) và `data/archive/demo/reader/two-works/` (`df4e5cb`). Mỗi sản phẩm có README, manifest/hash và được giữ trong Git để dùng ngay, không phải sinh lại bundle. Không chứa model cache/khóa/control local. Chưa có xác nhận bên nhận tích hợp.

Đã push các commit lên nhánh `feature/faiss-reader` và cập nhật PR #17. Ngày 22/11 đã lưu rồi tải lại kiểm Coreach: C38/C42/C46 mỗi task có đúng một report cho PR #17, gắn PR bằng Add link; C42 Done, C38/C46 giữ đang thực hiện. Deadline, lead, contributors và mô tả đều được giữ nguyên. Chưa có xác nhận bên nhận tích hợp. Không tự merge PR, thay SPEC, giảm yêu cầu public/RAG hoặc khởi động lại máy.

SPEC SHA256 `20cad4f96ad02f7eb253c054d4b9efd341ccabd743b7c7c0dc43d7d463c72aea`; Sheet `02_Cong_viec!A40:O52` đọc trực tiếp 22/11/2026. Nền P4 `36ad1d4`, develop `6e873a6`, bàn giao P3 `a0666cc`. [PR #17](https://github.com/w-w2504/UET.CS2046_6-G16-SmartLibAI/pull/17).
