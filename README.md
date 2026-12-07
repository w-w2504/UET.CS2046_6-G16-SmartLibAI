# SmartLibAI

SmartLibAI là thư viện sách tiếng Việt cho bài tập lớn Trí tuệ nhân tạo tại UET. Hệ thống hỗ trợ tìm sách theo ngữ nghĩa, gợi ý sách liên quan, đọc toàn văn và hỏi đáp RAG có dẫn chứng. Bản bàn giao có catalog 306 sách và phạm vi đọc toàn văn 10 tác phẩm.

## Chức năng và kiến trúc

| Chức năng | Cách thực hiện |
| --- | --- |
| Search | E5 đa ngôn ngữ tạo vector 384 chiều; FAISS xếp hạng sách theo metadata. |
| Recommendation | E5/FAISS xếp hạng sách tương tự, có lọc điều kiện sử dụng. |
| Reader | FastAPI đọc nội dung từ SQLite của snapshot. |
| RAG | E5/FAISS truy xuất đoạn sách; backend gọi Gemini khi có khóa API. |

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

Đặt cache `intfloat/multilingual-e5-small` đúng revision trong `models/hub/`. Nạp snapshot bàn giao đã được nhóm kiểm quyền và xác minh checksum; nếu cần dựng lại, khôi phục Reader v4 từ archive nội bộ theo [hướng dẫn Scope10](data/reader/scope10/README.md#nguồn-reader-v4-để-dựng-lại). Snapshot và model cache không nằm trong Git. Đặt `SNAPSHOT_ROOT=./data/snapshots`, `CONTROL_ROOT=./data/control/native-local`, `MODEL_ROOT=./models` trong `.env`. `GEMINI_API_KEY` chỉ cần cho câu trả lời RAG qua Gemini.

```powershell
$env:PYTHONPATH = "api;pipeline"
.\.venv\Scripts\python.exe -m uvicorn src.main:app --app-dir api --host 127.0.0.1 --port 8000
```

Ở terminal khác:

```powershell
npm --prefix web run dev
```

### Cấu hình Libby (RAG với Gemini)

Sau khi clone hoặc pull, thành viên cần lấy snapshot Scope10 đã được nhóm duyệt quyền sử dụng và cache `intfloat/multilingual-e5-small` đúng revision từ nhóm hoặc chuẩn bị theo [hướng dẫn triển khai](documents/DEPLOY.md#chuẩn-bị-snapshot-và-e5). Hai vùng dữ liệu này không nằm trong Git. Đặt snapshot tại `data/snapshots/local-rag-scope10-rc1/` và cache E5 trong `models/hub/` (hoặc đặt `MODEL_ROOT` tới thư mục cache có `hub/`). Không rebuild snapshot chỉ để chạy ứng dụng. Manifest SHA-256 của bản P3 đã đánh giá là `28388dc76381eb60c1c41ec7c6b1adc95df7bdf8e6127418982b31fdeb82c4ba`; bản rebuild có thể khác manifest do metadata build.

Tạo `.env` từ `.env.example` nếu chưa có, rồi đặt các giá trị sau cho **API chạy trực tiếp trên Windows**:

```dotenv
PUBLIC_ORIGIN=http://localhost:3000
SMARTLIBAI_LOCAL_CORE=true
SNAPSHOT_ROOT=./data/snapshots
CONTROL_ROOT=./data/control/native-local
MODEL_ROOT=./models
LLM_BASE_URL=https://generativelanguage.googleapis.com
LLM_MODEL=gemini-3.5-flash-lite
LLM_PROVIDER=gemini_developer
LLM_BILLING_MODE=free_only
GEMINI_API_KEY=
```

Điền khóa Gemini của **chính người chạy** vào `GEMINI_API_KEY` trong `.env` trên máy đó. `.env` đã được Git ignore; không đưa khóa vào commit, ảnh chụp màn hình hoặc frontend. `LLM_BASE_URL` và khóa đều cần để `rag_ready` có thể bật. Khóa phải có quyền dùng model đã cấu hình; việc có khóa không tự bảo đảm dịch vụ còn quota hoặc trả lời thành công. Khi không cấu hình khóa, Search, Recommendation và Reader vẫn hoạt động nhưng Libby không tạo câu trả lời qua Gemini.

Giữ API chạy bằng lệnh ở trên. Trong một terminal PowerShell khác tại root repository, đặt đường dẫn cho CLI (CLI đọc biến môi trường của terminal, không tự nạp `.env`) rồi xác minh và kích hoạt snapshot:

```powershell
$env:PYTHONPATH = "api;pipeline"
$env:SNAPSHOT_ROOT = "$PWD\data\snapshots"
$env:CONTROL_ROOT = "$PWD\data\control\native-local"
.\.venv\Scripts\python.exe -m ai_library.cli validate --snapshot local-rag-scope10-rc1
.\.venv\Scripts\python.exe -m ai_library.cli activate --snapshot local-rag-scope10-rc1
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health |
  Select-Object snapshot_id, catalog_ready, search_ready, recommend_ready, rag_ready
```

Chỉ tiếp tục khi `validate` và `activate` đều báo `status: ok`. Khi health có `snapshot_id=local-rag-scope10-rc1` và `rag_ready=True`, mở `http://localhost:3000/`, chọn một sách có toàn văn, vào Reader và hỏi Libby trong chương đang đọc. Bước này sẽ gửi yêu cầu tới Gemini và có thể dùng quota của khóa cá nhân. Kiểm tra cấu hình và health không gọi Gemini. Với Docker, `compose.yaml` nạp `.env` cho API; overlay `compose.core.local.yaml` đặt `GEMINI_API_KEY` thành rỗng để chạy core local không gọi Gemini, nên không dùng nguyên overlay đó để thử Libby đầy đủ. Xem thêm [Docker và Caddy](documents/DEPLOY.md). Demo giao diện không cần API: `npm --prefix web run dev:demo -- --port 3001 --strictPort`.

## Kiểm thử

```powershell
$env:PYTHONPATH = "api;pipeline;pipeline/scripts"
.\.venv\Scripts\python.exe -m pytest api/tests pipeline/tests
npm --prefix web run build
docker compose config --quiet
```

## Kết quả đánh giá và giới hạn

| Tính năng | Kết quả TEST đã khóa | Tình trạng |
| --- | --- | --- |
| Semantic Search | nDCG@10: BM25 0,7542; E5 + FAISS 0,8110; RRF 0,7953 | Giữ E5 + FAISS; N01 chưa nghiệm thu chính thức. |
| Recommendation | E5 P@5 0,916667; nDCG@5 0,769123 | Báo cáo kỹ thuật có điều kiện; TEST tái sử dụng, chưa nghiệm thu chính thức. |
| RAG | Citation structure 3/3; claim support được xác nhận 6/6; false refusal 3/6 | Phạm vi 10 tác phẩm, 18 câu TEST; answer correctness và semantic citation correctness chưa được chấm riêng. |

Ba báo cáo trong `evaluation/` nêu protocol, baseline, giới hạn và cách truy xuất evidence. Archive evidence nội bộ do nhóm quản lý, cần liên hệ nhóm để xin quyền truy cập; dữ liệu hạn chế quyền không được phân phối từ repository công khai. Toàn văn và ảnh bìa tuân theo [NOTICE](data/reader/scope10/NOTICE.md) và provenance tương ứng.
