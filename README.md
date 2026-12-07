# SmartLibAI

SmartLibAI là thư viện sách tiếng Việt cho môn Trí tuệ nhân tạo (CS2046). Người đọc có thể tìm sách theo ngữ nghĩa, nhận gợi ý từ sách yêu thích, đọc toàn văn và hỏi trợ lý RAG có dẫn chứng.

## Demo nội bộ

| Chức năng | Dữ liệu trình diễn |
| --- | --- |
| Danh mục, tìm kiếm và gợi ý | 306 ấn bản đã duyệt metadata và mô tả để dùng trong demo |
| Đọc toàn văn | Corpus scope10 gồm 10 tác phẩm đã được người dùng nghiệm thu trải nghiệm đọc, 94 mục đọc trong snapshot thử nghiệm. |
| Hỏi đáp RAG | Snapshot thử nghiệm `local-rag-scope10-rc1` có 1.385 vector đoạn và 10 chỉ mục theo sách. Trợ lý dẫn về đoạn sách hoặc mục tác giả và mô tả. |

Các snapshot `local-*` dùng trong phạm vi localhost. [Đặc tả hệ thống](documents/SPEC.md) · [Hướng dẫn triển khai](documents/DEPLOY.md) · [Dữ liệu và cách build snapshot](data/README.md)

## Cấu trúc dự án

| Thư mục | Vai trò |
| --- | --- |
| [`web/`](web/README.md) | Giao diện React và Vite, cùng bộ kiểm trình duyệt |
| `api/` | FastAPI cho Catalog, Search, Recommendation, Reader và RAG |
| [`pipeline/`](pipeline/README.md) | Kiểm dữ liệu đầu vào, sinh vector E5, đóng gói SQLite và FAISS |
| [`contracts/`](contracts/README.md) | Hợp đồng API và dữ liệu kiểm thử |
| [`data/`](data/README.md) | Các bộ dữ liệu, chỉ mục và hồ sơ đánh giá |
| [`search-evaluation/`](search-evaluation/protocol_final.md) | Protocol và [báo cáo đánh giá Semantic Search Scope10](search-evaluation/handoff/semantic_search_evaluation_report.md) |
| `documents/` | Đặc tả hệ thống và hướng dẫn triển khai |

Caddy phục vụ web qua HTTPS và chuyển `/api/v1` đến FastAPI trong mạng Compose. E5 tạo vector trên CPU, FAISS tìm các vector gần nhất và SQLite cung cấp nội dung sách. Backend gọi Gemini để viết câu trả lời từ các đoạn đủ căn cứ. Câu hỏi về tác giả và mô tả tra trực tiếp SQLite.

## Chạy local trên Windows

### 1. Cài dependencies và chuẩn bị dữ liệu

Từ thư mục gốc, dùng PowerShell. Nếu `.venv` đã có dependencies, có thể bỏ qua bước cài Python.

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r api/requirements.txt -r pipeline/requirements-embedding.txt
npm --prefix web ci
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Đặt cache model E5 đúng revision tại `models/hub/`. Danh mục phát hành có tối thiểu 200 sách, không giới hạn tối đa 300; Reader/RAG cần ít nhất 10 `work_id` khác nhau. Bản hiện tại giữ 306 sách và 10 tác phẩm toàn văn. Clean checkout của PR #44 đã tự build được snapshot scope10 từ bốn file Reader v4 trong Git; xem [quy trình build, kích hoạt và giới hạn phân phối](data/reader/scope10/README.md). Snapshot được build có cùng 14/14 payload với release đã evaluation, nhưng manifest khác ở metadata build. [Chuẩn bị snapshot và E5](documents/DEPLOY.md#chuẩn-bị-snapshot-và-e5)

Chỉnh các dòng sau trong `.env` ở thư mục gốc. Điền khóa Gemini của bạn vào `GEMINI_API_KEY` ở máy chạy backend.

```dotenv
PUBLIC_ORIGIN=http://127.0.0.1:8000
SMARTLIBAI_LOCAL_CORE=true
SNAPSHOT_ROOT=./data/snapshots
CONTROL_ROOT=./data/control/native-local
MODEL_ROOT=./models
LLM_BASE_URL=https://generativelanguage.googleapis.com
LLM_MODEL=gemini-3.5-flash-lite
GEMINI_API_KEY=
```

### 2. Chạy API và frontend

Terminal 1 chạy FastAPI.

```powershell
$env:PYTHONPATH = "api;pipeline"
.\.venv\Scripts\python.exe -m uvicorn src.main:app --app-dir api --host 127.0.0.1 --port 8000
```

Terminal 2 chạy frontend. Vite chuyển `/api/v1` tới FastAPI.

```powershell
npm --prefix web run dev
```

### 3. Kích hoạt snapshot và thử RAG

Giữ API đang chạy. Mở terminal PowerShell khác tại thư mục gốc và chạy `validate` trước. Khi kết quả có `"status": "ok"`, tiếp tục với `activate`.

```powershell
$env:PYTHONPATH = "api;pipeline"
$env:SNAPSHOT_ROOT = "$PWD\data\snapshots"
$env:CONTROL_ROOT = "$PWD\data\control\native-local"

.\.venv\Scripts\python.exe -m ai_library.cli validate --snapshot local-rag-scope10-rc1
.\.venv\Scripts\python.exe -m ai_library.cli activate --snapshot local-rag-scope10-rc1
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health |
  Select-Object snapshot_id, rag_ready
```

Khi health báo `local-rag-scope10-rc1` và `rag_ready=True`, mở [SmartLibAI](http://localhost:3000/?snapshot_id=local-rag-scope10-rc1). Chọn cuốn có toàn văn như *Con nhà nghèo*, mở **Đọc ngay** rồi bấm **Trợ lý AI**. Thử hỏi một chi tiết trong chương đang đọc hoặc bấm gợi ý tóm tắt chương. Trình duyệt dùng bộ dữ liệu đã chọn trong URL, có thể chuyển tại chỗ bằng nút **Tải dữ liệu mới**. Manifest bàn giao phải có `thresholds.rag=-1.0`; RC1 gốc có `null` chỉ là bản trước khóa ngưỡng.

Nếu chỉ muốn xem giao diện bằng dữ liệu mẫu, chạy `npm --prefix web run dev:demo -- --port 3001 --strictPort` rồi mở [frontend demo](http://localhost:3001/).

## Dành cho người phát triển

- [Triển khai bằng Docker và Caddy](documents/DEPLOY.md)
- [Cách build snapshot và đầu vào dữ liệu](data/README.md)
- [Cách chạy kiểm thử frontend](web/README.md)

## Đánh giá chất lượng

- [Báo cáo chất lượng Recommendation trên corpus 306 sách (C40 có điều kiện)](documents/C40-306-quality.md): báo cáo kỹ thuật có điều kiện trên bản dựng local `local-rag-scope10-rc1` (chưa có quyết định nghiệm thu chính thức của nhóm). Nhãn thật, summary, evidence và hồ sơ đối chiếu chi tiết giữ nội bộ ngoài Git public.
