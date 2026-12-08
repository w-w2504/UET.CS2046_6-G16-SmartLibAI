# SmartLibAI

SmartLibAI là thư viện sách tiếng Việt cho bài tập lớn Trí tuệ nhân tạo tại UET. Hệ thống hỗ trợ tìm sách theo từ khóa và ngữ nghĩa, gợi ý sách liên quan, đọc toàn văn và hỏi đáp RAG có dẫn chứng. Snapshot Scope10 dùng để chạy local có danh mục 306 ấn bản và toàn văn 10 tác phẩm.

## Chức năng và kiến trúc

| Chức năng | Cách thực hiện |
| --- | --- |
| Search | Hybrid RRF gộp BM25 và E5 + FAISS với trọng số 50/50. Backend tạo BM25 từ metadata của snapshot và dùng FAISS 384 chiều. |
| Recommendation | E5/FAISS xếp hạng sách tương tự, có lọc điều kiện sử dụng. |
| Reader | FastAPI đọc nội dung từ SQLite của snapshot. |
| RAG | E5 và FAISS truy xuất đoạn sách. Backend gọi Gemini khi có khóa API. |

React/Vite trong `web/` gọi FastAPI trong `api/`. `pipeline/` chuẩn hóa dữ liệu, tạo embedding và đóng gói snapshot SQLite/FAISS. Caddy và Docker Compose phục vụ triển khai.

## Cấu trúc

| Vị trí | Vai trò |
| --- | --- |
| [`web/`](web/README.md) | Giao diện, assets và kiểm thử frontend |
| `api/` | API, dịch vụ AI và kiểm thử backend |
| [`pipeline/`](pipeline/README.md) | Công cụ dựng và xác minh snapshot |
| [`data/`](data/README.md) | Input hiện hành, Reader v4, provenance và snapshot local |
| [`contracts/`](contracts/README.md) | Schema và fixture hợp đồng |
| `documents/` | [SPEC](documents/SPEC.md) và [hướng dẫn triển khai](documents/DEPLOY.md) |
| `evaluation/` | [Search](evaluation/SEMANTIC_SEARCH.md), [Recommendation](evaluation/RECOMMENDATION.md), [RAG](evaluation/RAG.md) |

## Cài đặt và chạy local trên Windows

Từ root repository trong PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r api/requirements.txt -r pipeline/requirements-embedding.txt
npm --prefix web ci
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Đặt bản phát hành Scope10 gồm 300 sách và 10 tác phẩm toàn văn vào `data/snapshots/public-rag-scope10-v1/`. Chuẩn bị cache E5 đúng revision trong `models/hub/`. Model cache và snapshot runtime được bàn giao hoặc tạo riêng ngoài Git. [Kiểm tra checksum và dựng lại Scope10](data/reader/scope10/README.md#nguồn-reader-v4-để-dựng-lại) · [Chuẩn bị cache E5](documents/DEPLOY.md#chuẩn-bị-snapshot-và-e5)

### Cấu hình Libby (RAG với Gemini)

Đặt cấu hình sau trong `.env` trước khi chạy API trực tiếp trên Windows.

```dotenv
PUBLIC_ORIGIN=http://localhost:3000
SMARTLIBAI_LOCAL_CORE=false
SNAPSHOT_ROOT=./data/snapshots
CONTROL_ROOT=./data/control/native-local
MODEL_ROOT=./models
LLM_BASE_URL=https://generativelanguage.googleapis.com
LLM_MODEL=gemini-3.5-flash-lite
LLM_PROVIDER=gemini_developer
LLM_BILLING_MODE=free_only
GEMINI_API_KEY=
```

Điền `GEMINI_API_KEY` trong `.env` nếu cần hỏi đáp qua Gemini. Khi để trống, Search, Recommendation và Reader vẫn chạy với snapshot đã kích hoạt. Git bỏ qua `.env`.

Chạy FastAPI và Vite từ gốc repo, mỗi lệnh trong một terminal riêng.

```powershell
$env:PYTHONPATH = "api;pipeline"
.\.venv\Scripts\python.exe -m uvicorn src.main:app --app-dir api --host 127.0.0.1 --port 8000
```

```powershell
npm --prefix web run dev
```

Trong terminal thứ ba, đặt đường dẫn cho CLI, xác minh và kích hoạt snapshot. CLI đọc biến môi trường của terminal.

```powershell
$env:PYTHONPATH = "api;pipeline"
$env:SNAPSHOT_ROOT = "$PWD\data\snapshots"
$env:CONTROL_ROOT = "$PWD\data\control\native-local"
.\.venv\Scripts\python.exe -m ai_library.cli validate --snapshot public-rag-scope10-v1
.\.venv\Scripts\python.exe -m ai_library.cli activate --snapshot public-rag-scope10-v1
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health |
  Select-Object snapshot_id, catalog_ready, search_ready, recommend_ready, rag_ready
```

Khi `validate` và `activate` đều báo `status: ok`, mở `http://localhost:3000/`. Để thử Libby qua Gemini, kiểm tra `rag_ready=True` rồi đặt câu hỏi về chương đang đọc. Lượt hỏi có thể dùng quota của khóa cá nhân. Demo giao diện chạy riêng bằng `npm --prefix web run dev:demo -- --port 3001 --strictPort`. [Hướng dẫn Docker và Caddy](documents/DEPLOY.md)

## Khi nào cần dựng lại E5 và FAISS

| Thay đổi dữ liệu | Việc cần làm |
| --- | --- |
| Tiêu đề, tác giả, mô tả hoặc nhãn thể loại/chủ đề làm đổi văn bản đầu vào E5 | Tạo lại embedding của các ấn bản bị đổi. Dựng chỉ mục FAISS sách và mapping cho snapshot mới. |
| Thêm hoặc bỏ sách khỏi tập được phép lập chỉ mục | Tạo embedding cho sách mới và cập nhật FAISS cùng mapping theo tập sách mới. |
| Toàn văn, cách chia chương hoặc cách chia chunk thay đổi | Tạo lại chunk, embedding và chỉ mục RAG của các sách bị ảnh hưởng. |
| Chỉ đổi trường hiển thị hoặc lọc trong danh mục, như năm xuất bản | Dựng lại SQLite trong snapshot. Dùng lại vector khi đầu vào E5 giữ nguyên. |
| Chuyển kiểu xếp hạng sang hybrid | Chạy lại backend với mã mới. Backend tạo BM25 khi nạp snapshot và dùng lại vector E5 cùng FAISS sách. |
| Chỉ đổi ảnh bìa, giao diện hoặc vị trí lưu tài liệu | Dùng lại vector và FAISS. |

Bản Scope10 dựng từ Reader v4 đã kiểm checksum dùng lại FAISS sách của Reader v4 và dựng chỉ mục RAG theo chương. Khi chỉ cài hoặc chạy lại ứng dụng, dùng snapshot đã bàn giao. [Dữ liệu và quy trình dựng snapshot](data/README.md)

## Cập nhật bản triển khai Docker

Trên VM, cập nhật checkout tới commit phát hành trên `develop`, build image API, web và pipeline, rồi khởi động lại stack Caddy bằng Compose. Kiểm tra snapshot đang phục vụ, ảnh bìa, Search, Gợi ý và Reader. Với RAG, snapshot public cần có chỉ mục đoạn và API cần khóa Gemini. [Lệnh cập nhật và kiểm tra sau deploy](documents/DEPLOY.md#cập-nhật-và-khôi-phục)

## Kiểm thử

```powershell
$env:PYTHONPATH = "api;pipeline;pipeline/scripts"
.\.venv\Scripts\python.exe -m pytest api/tests pipeline/tests
npm --prefix web run build
docker compose config --quiet
```

## Kết quả đánh giá và giới hạn

| Tính năng | Kết quả đánh giá | Tình trạng |
| --- | --- | --- |
| Hybrid Search | TEST v3 cân bằng, nDCG@10 **0,8697** với RRF, **0,8619** với BM25 và **0,8548** với E5 + FAISS. | Điểm v3 do AI chấm tạm. N01 cần đo trên bản hybrid ở VM tham chiếu. |
| Recommendation | E5 P@5 0,916667; nDCG@5 0,769123 | Báo cáo kỹ thuật có điều kiện; TEST tái sử dụng, chưa nghiệm thu chính thức. |
| RAG | Citation structure 3/3; claim support được xác nhận 6/6; false refusal 3/6 | Phạm vi 10 tác phẩm, 18 câu TEST; answer correctness và semantic citation correctness chưa được chấm riêng. |

Ba báo cáo trong `evaluation/` nêu protocol, baseline, giới hạn và cách truy xuất evidence. Archive evidence nội bộ do nhóm quản lý, cần liên hệ nhóm để xin quyền truy cập; dữ liệu hạn chế quyền không được phân phối từ repository công khai. Toàn văn và ảnh bìa tuân theo [NOTICE](data/reader/scope10/NOTICE.md) và provenance tương ứng.
