# Frontend SmartLib AI — C04, Reader C18 và Gợi ý C27

React 18 + TypeScript + Vite 5, CSS và Lucide. Dùng Node.js 22 như Dockerfile.

## Chạy tại máy

Từ thư mục `web`, chạy `npm ci` để cài đúng lockfile.

- `npm run dev:demo`: danh mục/chi tiết/tìm kiếm/gợi ý dùng dữ liệu C02 để thử UI. Reader dùng API riêng hoặc chương mẫu bật chủ động như bên dưới. Mở URL Vite in ra (mặc định http://localhost:3000).
- `npm run dev`: API thật, proxy `/api/v1` tới `http://localhost:8000`.
- `npm run build`: kiểm tra TypeScript và tạo `dist/`.
- `npm run preview`: xem bản production đã build; không có mock và cần cấu hình phục vụ API để tích hợp.
- `node scripts/check-demo.mjs`: kiểm tra fixture và các trạng thái demo.

Dừng server cũ bằng Ctrl+C trước khi đổi lệnh. Vite có thể chọn cổng khác khi 3000 đang bận.

Nếu từng chạy API thật bằng `$env:VITE_DEMO_MODE="false"`, biến đó trong terminal sẽ ghi đè `.env.demo`. Muốn chuyển chắc chắn sang mock, dừng Vite cũ rồi chạy:

```powershell
cd web # Chỉ chạy dòng này khi đang ở thư mục gốc repo
$env:VITE_DEMO_MODE = "true"
npm run dev:demo -- --host localhost --port 3001 --strictPort
```

Mở `http://localhost:3001/`. Danh mục/Search demo không gửi request tới backend, nên không cần Uvicorn. Health trả 200 ở API thật chỉ cho biết API nhận được request; phải xem các cờ readiness, không suy ra Books/Search đã có dữ liệu. Demo C02 có 20 sách metadata-only nên bộ lọc toàn văn trên `/search` sẽ trả rỗng.

### Frontend nối API bình thường, không dùng mock

Mở hai terminal PowerShell tại thư mục gốc repo. Terminal API:

```powershell
$projectRoot = (Get-Location).Path
$env:PYTHONPATH = "$projectRoot\pipeline"
$env:SNAPSHOT_ROOT = "$projectRoot\data\snapshots"
$env:CONTROL_ROOT = "$projectRoot\data\control"
$env:MODEL_ROOT = "$projectRoot\models"
& "$projectRoot\.venv\Scripts\python.exe" -m uvicorn src.main:app --app-dir "$projectRoot\api" --host localhost --port 8000
```

Terminal frontend:

```powershell
cd web
$env:VITE_DEMO_MODE = "false"
npm run dev -- --host localhost --port 3000 --strictPort
```

Mở `http://localhost:3000/` trong tab mới. API docs ở `http://localhost:8000/docs`. `npm ci` là bước cài dependency theo lockfile khi môi trường chưa được chuẩn bị. Các lệnh trên dùng Python/dependency trong `.venv` hiện có; không dùng runner fixture trong openspec/tmp hoặc `dev:demo`.

Để Search chạy E5 thật, cần snapshot được kiểm nhận gồm `catalog.sqlite`, `books.faiss`, `mapping.jsonl`, `manifest.json` dưới `data/snapshots/<snapshot_id>/`, con trỏ `data/control/active.json` và model/tokenizer đúng revision trong cache `models/hub` của C08. Dependency encoder theo `pipeline/requirements-embedding.txt`. Thiếu kho hoặc model thì API trả 503; frontend khởi động được không đồng nghĩa Search/E5 đã sẵn sàng. Không đổi tên bundle C11/C14 nội bộ thành snapshot phục vụ.

`check_search_filters.py` kiểm bộ lọc toàn văn trên đường dẫn `/search`. Kiểm thử trang chủ bằng `python -B web/tests/check_catalog_browser.py` từ gốc repo với Playwright và Edge. Chạy frontend HTTP trên cổng 3000 và demo trên cổng 3001. Bộ kiểm thử dùng HTTP mock cho danh mục, gợi ý và tìm kiếm.

## Phần dùng chung

- `App.tsx`: khung trang, route, 404 và Back/Forward bằng History API.
- `components/Header.tsx`: thanh điều hướng, số sách đã chọn.
- `components/ui.tsx`: `Button`, `Input` có label, `LoadingState`, `EmptyState`, `ErrorState` có callback thử lại.
- `components/BookCard.tsx`: nhận `book: BookSummary` và `onNavigate`.
- `styles/index.css`: màu/font, layout và breakpoint; giữ màu và kích thước theo mục 13.4 đặc tả.
- `services/apiClient.ts`: đầu mối gọi API; demo chỉ bật khi Vite DEV và `VITE_DEMO_MODE=true`.
- `services/readerClient.ts`: transport Reader riêng, kiểm tra contract chương/snapshot và timeout 12 giây; không tự chuyển sang demo khi API lỗi.
- `services/demo.ts`: mô phỏng API bằng dữ liệu C02; tìm chuỗi và danh sách gợi ý chỉ để thử UI, chưa phải thuật toán AI.
- `services/c02Catalog.ts`, `catalogParser.ts`: đọc/kiểm tra JSONL và chuyển sang kiểu dữ liệu frontend; không sao chép sách vào component.
- `services/taxonomy.ts`: đổi mã thể loại/chủ đề sang nhãn tiếng Việt từ `data/taxonomy.json`.
- `types/api.ts`: contract API; chương có `text/paragraphs` bên trong `chapter`, nguồn API chỉ `approved` và có `reviewed_at`.
- `services/demoTypes.ts`: type dữ liệu nhập/demo riêng, giữ nguyên trạng thái nguồn `pending/rejected` và ngày duyệt có thể null; không thay đổi quyền dữ liệu C02.
- `services/navigation.ts`: `withSnapshot(path)` cho href và điều hướng; ưu tiên snapshot trên URL, sau đó trạng thái tab. App tự áp dụng helper khi gọi `onNavigate`.

Điểm tích hợp: `src/pages/SearchPage.tsx` xử lý trang tìm kiếm ngữ nghĩa. `src/pages/ExplorePage.tsx` xử lý danh mục C15, phân trang và tìm kiếm nhanh. Bộ lọc trên trang tìm kiếm ngữ nghĩa được lưu riêng để người đọc quay lại đúng bộ lọc và trang danh mục đang xem.

## Route và bàn giao

### Giao diện đọc Warm Paper Editorial

Nút **Đọc ngay** trên trang chi tiết mở bìa quanh gáy bằng Framer Motion. Chuyển cảnh dùng cùng kích thước CSS với trang đọc, giữ lớp giấy tới khi nội dung hoặc lỗi có thể thử lại đã sẵn sàng. Hỗ trợ `prefers-reduced-motion` và ngăn focus lọt xuống trang phía sau lúc mở sách.

Reader có hai trang từ 900px, một trang cuộn dọc trên điện thoại; thanh công cụ desktop cao 56px. Viền bìa dùng `getBookPalette`, giấy kem `#FCFBF9`, sepia `#F4ECD8`, ban đêm `#1C1917`. Ngăn AI mặc định đóng; từ 1200px ngăn này đẩy sách sang trái mà không đổi kích thước trang/cỡ chữ; bên dưới dùng dialog có Escape và giữ focus. Phím trái/phải, mục lục, ghi chú, bookmark, prefetch và khôi phục vị trí đọc giữ luồng hiện có.

Thanh tiến độ chỉ hiển thị ước tính theo chương và trang hoặc vị trí cuộn, không thay kho lưu tiến độ. `readerClient.ts` chưa có tóm tắt/hỏi đáp AI; các vùng tóm tắt, câu hỏi và ô gửi trong ngăn kéo được hiển thị ở trạng thái chưa khả dụng, không gửi request QA hay tạo câu trả lời giả.

Kiểm thử bằng dữ liệu tổng hợp: `tests/check_reader_design.py`, `tests/check_reader_journal.py`, `tests/check_bookshelf_browser.py` và `tests/check_reader_browser.py`. Các script dùng Playwright/Edge hiện có; kiểm tra bản dựng bằng `npm run build` và `node scripts/check-demo.mjs`.

### Các route

- `/`: Trang chủ với ô tìm kiếm gọn và lưới ảnh bìa. Khi chưa tìm kiếm, sách được gợi ý xếp đầu danh mục nếu có; khi tìm, danh sách theo thứ tự kết quả Search.
- `/search`: Tìm sách theo nhu cầu với bộ lọc tác giả, thể loại và toàn văn.
- `/books/:book_id`: Chi tiết — phối hợp P3.
- `/library`: Tủ sách trên trình duyệt với ba mục Đã lưu, Yêu thích và Lịch sử đọc, có nút Đọc tiếp để mở chương gần nhất.
- `/recommendations`: Gợi ý C27 — dùng tối đa 3 tác phẩm được yêu thích gần nhất, có bộ lọc, lý do từ API và thao tác ẩn/thử lại. Danh sách yêu thích được lưu trên trình duyệt riêng với sách đã lưu.
- `/recommendations?similar=<book_id>&snapshot_id=<snapshot>`: Sách tương tự tạm, không thay sở thích đã lưu; có nút Dùng làm sở thích.
- `/read/:book_id/:chapter_id`: Reader toàn màn hình, có mục lục, Trước/Sau và lỗi/thử lại riêng vùng đọc. `/read/:book_id` tải mục lục rồi chuyển sang chương đầu cùng snapshot.

### Kiểm tra Reader khi C02 chưa có chương

Chạy `npm run dev` hoặc `npm run dev:demo`, mở `http://localhost:3000/read/B_reader_fixture?reader_fixture=1&snapshot_id=reader-fixture-v1` (thay cổng nếu cần). Trong bảng demo có link **Kiểm tra trình đọc bằng chương mẫu** dẫn tới cùng bộ chương tự viết. Đây là bộ dữ liệu kiểm thử riêng, không phải toàn văn của sách C02.

Chỉ khi Vite DEV và có `reader_fixture=1`, Reader mới nạp chương mẫu. Thiếu cờ này, Reader gọi API thật; lỗi được hiển thị, không tự thay bằng chương giả. Cả fixture Reader lẫn catalog thô C02 đều không được đưa vào bundle production. Chế độ demo danh mục và fixture Reader không tự chia sẻ snapshot.

Sách C02 có `fulltext_approved=false` vẫn hiển thị **Chỉ có thông tin sách**, cùng nút **Đọc sách/Đọc** bị disabled ở thẻ sách, chi tiết và kết quả gợi ý. Link kiểm thử Reader không mở khóa toàn văn cho sách C02. API đọc thật và tích hợp toàn văn thuộc C25/C29, chưa được chứng minh bằng fixture này.

### Bàn giao P4

- File chính: `web/src/pages/ReaderPage.tsx`, nhận `bookId`, `chapterId?`, `snapshotId?`, `fixture?`, `onNavigate` từ App.
- App cung cấp main và ẩn Header/footer chung khi đọc; CSS Reader dùng `.reader-studio`, `.reader-hardcover` và các lớp Reader riêng.
- `readerClient.ts` gọi `GET /books/:book_id/chapters` và `GET /chapters/:chapter_id`, truyền snapshot đã nhận, kiểm tra ID/quan hệ/offset Unicode và bỏ response đến muộn.
- Retry chỉ tải lại chương bị lỗi, không reload mục lục/toàn trang hoặc gọi QA. Đổi sách/snapshot bỏ trạng thái đọc cũ. Khung QA hiện là thông báo chưa khả dụng; chưa triển khai hỏi đáp/highlight citation.

Các trang danh mục/chi tiết/gợi ý dùng API client chuyển giữa demo và API thật; Reader giữ transport riêng như trên. State demo C02 dùng `ai_library_demo_c02_v1`, tách với `ai_library_v1`; không lưu ID mẫu vào phiên thật. Không đưa khóa Gemini vào frontend.

Liên kết nội bộ giữ `snapshot_id` nếu đã có, kể cả mở bằng href; snapshot trên URL được ưu tiên khi gọi API thật. Health chỉ khởi tạo phiên chưa có snapshot, không tự chuyển snapshot đang dùng. Demo chỉ có một bộ C02 nên query snapshot trong demo dùng để thử giữ URL, không mô phỏng nhiều phiên bản dữ liệu. C27 bổ sung nút Tải dữ liệu mới trên Gợi ý và đối chiếu xung đột ID/work trước khi gửi theo mục 13.5.

Chi tiết C27, optional fields trong `ai_library_v1`, điểm nối DetailPage cho P3, cấu hình snapshot P4 thật, lệnh kiểm thử và bằng chứng local: [documents/C27.md](../documents/C27.md). Khi Similar có tập ẩn tạm, client dùng POST Recommend vì GET Similar không nhận exclude; sở thích đã lưu vẫn giữ nguyên. Frontend không tự tính score/lý do hoặc suy eligibility.

tabStorage kiểm tra cấu trúc trước khi dùng, báo trạng thái lưu lỗi và giữ lựa chọn trong bộ nhớ nếu sessionStorage không hoạt động. Điều hướng đặt focus vào vùng main; form tìm kiếm không lấy focus khỏi ô nhập khi nhận kết quả.

## Dữ liệu C02 và cách bổ sung sách

Nguồn duy nhất của demo là `data/raw/sample_batch/catalog.jsonl`, lấy nguyên byte từ commit `a9fa1d1` của PR #1 (C02). File gốc có 20 sách, các nguồn đang `pending`, `fulltext_approved=false`. Giao diện hiển thị đúng trạng thái Chờ duyệt và không tự bật Đọc/QA. Việc sử dụng local để thử UI không thay đổi trạng thái duyệt nguồn.

Khi có sách mới:

1. Thêm một dòng JSON vào `data/raw/sample_batch/catalog.jsonl`, cùng schema C02: `book_id`, `work_id`, `title`, `authors[]`, `genres[]`, `topics[]`, `summary`, `language`, `sources[]`, `cover_url`, `fulltext_approved`.
2. Cấp `book_id` mới cho mỗi ấn bản; giữ cùng `work_id` nếu là các ấn bản của một tác phẩm. Không tái sử dụng ID đã cấp cho sách khác. Nguồn giữ đủ `source_id`, `content_type`, URL, ghi chú và trạng thái quyền.
3. Nếu có mã thể loại/chủ đề mới, bổ sung nhãn vào `data/taxonomy.json`. Mã không có nhãn vẫn hiển thị được bằng chính mã đó.
4. Lưu file và refresh trình duyệt. Không cần sửa `BookCard`, danh sách hay trang chi tiết. Danh mục tự phân trang 20 sách/trang; sách mới dùng được trong tìm kiếm minh họa và lựa chọn gợi ý.

JSON sai hoặc ID trùng sẽ hiện lỗi kèm tên file/dòng; không âm thầm bỏ sách lỗi. Dữ liệu C02 được nạp động chỉ trong dev demo, không đưa catalog thô vào bundle production.

Adapter demo có thể nhận toàn văn qua file tùy chọn `data/raw/sample_batch/chapters.jsonl`: `book_id`, `chapter_id`, `order_no`, `title`, `paragraphs[]` (chuỗi). Nút Đọc chỉ bật khi có đủ quyền đã duyệt và chương tương ứng. Mock chương đã theo contract SPEC 12.4, nhưng transport Reader chưa nối adapter demo; cần thống nhất tích hợp riêng trước khi dùng toàn văn demo. Không tự tạo văn bản cho sách chỉ có metadata. Demo chưa bật RAG.

Khi chuyển sang API thật bằng `npm run dev`, frontend tiếp tục nhận các trường cùng hợp đồng qua `/api/v1/books`, `/books/:id`… Sách mới ở backend sẽ xuất hiện qua API sau khi nhóm nhập/phát hành dữ liệu; không phải sửa component. Phần backend danh mục trên nhánh hiện tại vẫn là skeleton, nên demo C02 chưa đồng nghĩa API thật đã được triển khai.

## Checklist kiểm tra thủ công

1. Chạy demo: xem 20 sách C02, mở chi tiết và nguồn Chờ duyệt; chọn sở thích, mở Gợi ý. Bộ C02 hiện chưa có sách đọc được.
2. Mở URL chương mẫu ở trên, kiểm tra mục lục/chuyển chương, header/footer, Back/Forward và reload. Thử route không có cờ mẫu để xác nhận lỗi API không tự biến thành chương mẫu. Route sai cấu trúc hiện 404.
3. Dùng bộ chọn trạng thái demo: tải chậm 2,5 giây, không kết quả, lỗi. Quay lại Bình thường để phục hồi. Với tìm kiếm/gợi ý, bấm gửi để xem trạng thái.
4. Tại 390 px và 1280 px: không tràn ngang, chữ đọc được, header và thao tác xuống dòng hợp lý.
5. Dùng Tab, Shift+Tab, Enter; kiểm tra skip link, label và focus rõ.
6. Chạy build trước khi bàn giao.

Kiểm tra tự động `node scripts/check-demo.mjs` gồm render route/layout Reader (SSR), contract chương demo, callback onRetry, liên kết snapshot, dữ liệu C02 và fallback storage. Browser checks tại `tests/check_reader_browser.py` và `tests/check_pr3_integration.py` kiểm tra Reader và giao diện gộp bằng Edge/Playwright đã cài, không thêm dependency npm. Dùng nơi xuất bằng chứng riêng để giữ nguyên kết quả cũ; SSR không thay cho kiểm tra trình duyệt.

C04 cung cấp nền tảng và dữ liệu C02 để làm song song, có phân trang danh mục. Thuật toán Search/Recommendation, bộ lọc đầy đủ, xử lý snapshot và nghiệp vụ QA thuộc các đầu việc tích hợp tiếp theo. Kiểm tra trực quan bằng trình duyệt vẫn cần thực hiện trước khi đánh dấu nghiệm thu UI.

## Kiểm thử Catalog C15

Chạy `npm run dev:demo` trong web để duyệt ảnh bìa và tên của 20 sách metadata. Bấm một thẻ để mở trang chi tiết. Mở `/search` để thử tìm kiếm theo tác giả, thể loại hoặc toàn văn.

Từ gốc repo chạy `node web/tests/check_catalog_data.mjs` để kiểm fixture nhiều trang mà không sửa dữ liệu nguồn. Demo dùng Intl.Collator tiếng Việt. HTTP giữ thứ tự API, vì khóa ICU của máy chủ không nhất thiết giống trình duyệt. Demo chỉ dùng snapshot nội bộ, Catalog HTTP giữ snapshot của phiên duyệt.
