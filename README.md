# AI Thư Viện (SmartLib AI) - Hệ thống Web AI Thư Viện

> **BTL môn học:** Trí tuệ nhân tạo (CS2046)  
> **Phiên bản:** 0.1 • Tháng 11/2026  
> **Tài liệu đặc tả chi tiết:** [`documents/SPEC.md`](documents/SPEC.md)

---

## 1. Giới thiệu tổng quan

Hệ thống **AI Thư Viện** cung cấp nền tảng số hóa danh mục sách và đọc trực tuyến kết hợp ba tính năng AI cốt lõi:
1. **Tìm kiếm ngữ nghĩa (Semantic Search):** Tìm sách tiếng Việt theo nhu cầu tự nhiên, kết hợp lọc tác giả, thể loại và trạng thái có toàn văn. Baseline đối chuẩn: `BM25`.
2. **Gợi ý theo nội dung (Content-based Recommendation):** Gợi ý tác phẩm phù hợp từ 1–3 cuốn sách sở thích, loại trừ các tác phẩm bị ẩn, cung cấp lý do gợi ý minh bạch (`shared_topic`, `shared_genre`, `content_similarity`). Baseline đối chuẩn: `TF-IDF & cùng thể loại`.
3. **Hỏi đáp có dẫn chứng (Evidence-grounded RAG QA):** Hỏi đáp độc lập trong đúng một ấn bản (`book_id`) đang đọc, trích dẫn chính xác đoạn văn (`citations`), từ chối trả lời nếu thiếu căn cứ (`insufficient_evidence`).

---

## 2. Cấu trúc thư mục dự án

Bố cục mã nguồn và tài liệu dưới đây bám các mục 2.1, 3.1, 9.3 và 14.6 của
[`documents/SPEC.md`](documents/SPEC.md), tài liệu gốc của toàn dự án.
Các module P4 và báo cáo được bổ sung theo commit riêng của từng task.

```text
UET.CS2046_6-G16-SmartLibAI/
├── .env.example               # Biến môi trường mẫu, không chứa secret thật
├── .gitignore
├── Caddyfile                  # HTTPS, static web và reverse proxy /api/v1
├── compose.yaml               # Web build, API một worker và pipeline theo lệnh
├── README.md
├── documents/
│   ├── SPEC.md                # Đặc tả gốc, căn cứ thiết kế và nghiệm thu
│   ├── C09.md                 # Hướng dẫn tạo vector sở thích
│   ├── C13.md                 # Hướng dẫn chọn và xếp hạng gợi ý
│   ├── C17.md                 # API Recommendation/Similar và eligibility dùng chung
│   ├── C23.md                 # Kiểm thử biên API Recommendation/Similar
│   └── C27.md                 # Giao diện gợi ý nối API thật và kiểm thử browser
├── specs/
│   └── p4/                    # Phân công, đặc tả task và nghiệm thu theo tuần
│       ├── README.md
│       ├── AGENTS.md
│       └── week-01/ ... week-04/
├── api/                       # Backend FastAPI, chỉ đọc catalog/index/model
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── src/
│   │   ├── main.py
│   │   ├── config.py
│   │   ├── middleware/        # request_id và xử lý request chung
│   │   ├── routes/            # API theo hợp đồng mục 12
│   │   ├── schemas/           # Pydantic request/response
│   │   └── services/          # Nạp snapshot và các thành phần phục vụ
│   └── tests/
├── pipeline/                  # Chuẩn bị dữ liệu/index offline
│   ├── Dockerfile
│   ├── pyproject.toml
│   ├── requirements.txt
│   ├── requirements-faiss.txt # Môi trường kiểm chứng FAISS của P4
│   ├── ai_library/
│   │   ├── cli.py             # import/build/validate/activate/rollback/list/remove
│   │   ├── importer.py
│   │   ├── schema.py          # SQLite theo mô hình mục 9.3
│   │   ├── text_utils.py
│   │   ├── collation.py
│   │   ├── faiss_smoke.py     # C05: kiểm chứng FAISS bằng fixture
│   │   └── book_index.py      # C14: nhận vector P3, tạo index/mapping và loader
│   └── tests/
├── web/                       # React + TypeScript + Vite
│   ├── Dockerfile
│   ├── package.json
│   ├── package-lock.json
│   ├── vite.config.ts
│   ├── src/
│   │   ├── App.tsx
│   │   ├── main.tsx
│   │   ├── components/
│   │   ├── pages/             # Khám phá, chi tiết, gợi ý và trình đọc
│   │   ├── services/          # API client, reader client, trạng thái tab
│   │   ├── fixtures/          # Dữ liệu mẫu, chỉ bật chủ động trong dev
│   │   ├── styles/
│   │   └── types/
│   └── tests/                 # Kiểm chứng browser của trình đọc
├── data/
│   ├── raw/                   # Batch nhập: catalog, chapters, taxonomy, registry
│   ├── reports/               # Báo cáo pipeline
│   ├── snapshots/             # Artefact phát hành bất biến
│   ├── control/               # Con trỏ active và điều phối vận hành
│   └── taxonomy.json          # Nguồn taxonomy biên tập hiện có
├── models/                    # Artefact encoder theo revision, giữ ngoài Git
└── openspec/                  # Quy trình và hồ sơ thực hiện, chỉ ở local
```

Layout của **snapshot hoàn chỉnh** phải theo mục 14.6:

```text
data/snapshots/<snapshot_id>/
├── catalog.sqlite
├── books.faiss
├── mapping.jsonl
├── chunks/<book_id>.faiss
└── manifest.json

data/control/
├── active.json
├── activation_request.json
├── activation_result.json
└── snapshots_registry.json

models/<revision>/...
```

Đây là cấu trúc artefact cần được pipeline tạo và kiểm định; các thư mục dữ liệu
trong Git chưa đồng nghĩa đã có snapshot hợp lệ. API mount snapshots/models
read-only và control read-write; pipeline nhập/build offline theo mục 14.6.
P3 sinh vector, P4 kiểm tra và xây FAISS/mapping; P1/P2 dùng chung index và vector.

Batch nhập chuẩn theo mục 3.1 chứa `catalog.jsonl`, `chapters.jsonl`,
`taxonomy.json`, `id_registry.json` và thư mục `raw/`. Importer hiện dùng taxonomy
chung hoặc đường dẫn `--taxonomy`; cách đóng băng taxonomy/registry cho từng batch
còn cần đồng bộ với hợp đồng chuẩn, không được coi công cụ hiện tại đã hoàn tất
yêu cầu này. Chi tiết hiện trạng importer tại mục 5.

Thành phần C14 gồm `books.faiss`, `mapping.jsonl`, `index_manifest.json`; đây là
bộ index để bàn giao và kiểm thử, còn snapshot hoàn chỉnh cần đầy đủ artefact
nêu trên. Tài liệu và bằng chứng P4 nằm tại [`specs/p4/`](specs/p4/README.md).
Hồ sơ `openspec/` được giữ local qua `.git/info/exclude`.

---

## 3. Tech Stack & Quyết định kỹ thuật

| Thành phần | Công nghệ / Thư viện đã chốt |
| :--- | :--- |
| **Frontend** | React 18, TypeScript, Vite, Lucide Icons, CSS Design System (Responsive 390px - 1280px) |
| **Backend API** | Python 3.11+, FastAPI, Pydantic v2, Uvicorn (1 worker) |
| **Vector Engine** | `faiss-cpu` (IndexFlatIP), PyTorch CPU, `multilingual-e5-small` |
| **Collation** | `PyICU` (locale `vi_VN`, strength `SECONDARY`) tạo `title_sort_key` |
| **LLM RAG** | Google Gemini Developer API (`gemini-3.5-flash-lite`, Free tier, Structured JSON) |
| **Reverse Proxy** | Caddy Server (Tự động cấp chứng chỉ HTTPS ACME, timeout 35s) |
| **Môi trường Cloud** | Google Compute Engine E2 custom (4 vCPU, 8 GiB RAM, Ubuntu 24.04 LTS) |

---

## 4. Hướng dẫn cài đặt và Chạy thử nghiệm

### 4.1. Chuẩn bị biến môi trường
Catalog, Search, Recommendation và Reader chạy được khi thiếu `.env`. Khi cần cấu hình runtime, chép `.env.example` thành `.env`:
```bash
cp .env.example .env
# Chỉnh sửa GEMINI_API_KEY nếu cần kiểm thử tính năng RAG
```

### 4.2. Chạy toàn bộ hệ thống bằng Docker Compose (Khuyên dùng)

Từ thư mục gốc, kiểm cấu hình và dựng ảnh API/web:

```bash
docker compose config --quiet
docker compose build api web
```

Khi dùng dữ liệu demo nội bộ, áp dụng cấu hình cổng loopback trong [hướng dẫn C46](specs/p4/week-03/C46.md). Mở trang chủ và `/api/v1/health` qua HTTPS của Caddy. Cổng 8000 của API nằm trong mạng Compose. Tập dữ liệu, model E5 và trạng thái sẵn sàng của từng chức năng được xác nhận riêng khi chạy.

### 4.3. Chạy từng phân hệ ở môi trường Local Development

#### Backend API (FastAPI):
```bash
cd api
python -m venv .venv
# Trên Windows:
.venv\Scripts\activate
# Trên Linux/macOS:
# source .venv/bin/activate

pip install -r requirements.txt -r ../pipeline/requirements-embedding.txt
pip install -e ../pipeline
uvicorn src.main:app --reload --port 8000
```

#### Query encoder E5 (C08)

C11 cung cấp `ai_library.e5_encoder.E5Encoder.encode_queries()`. C08 dùng chung package đó trong API. API image được build từ thư mục gốc bằng `docker build -f api/Dockerfile -t smartlib-api:c08 .` hoặc `docker compose build api`.

Trong Compose, API mount `./models` vào `/models` ở chế độ chỉ đọc. Chuẩn bị cache Hugging Face Hub bên ngoài tiến trình API với thư mục `models/hub/models--intfloat--multilingual-e5-small/`. Thư mục này chứa `blobs/` và `snapshots/fd1525a9fd15316a2d503bf26ab031a61d056e98/` với đầy đủ trọng số, tokenizer và cấu hình. Nếu chạy local, đặt `MODEL_ROOT` tới thư mục `models` đó. Encoder đọc cache local, giữ đúng revision và dùng lại instance trong worker. Sau khi bổ sung cache còn thiếu, khởi động lại worker hoặc tạo provider mới.

```python
from ai_library.e5_encoder import embedding_config
from src.config import settings
from src.services.query_encoder import QueryEncoderProvider, encode_query

# Tạo provider một lần trong vòng đời worker.
provider = QueryEncoderProvider(settings.model_path)
encoder = provider.get(embedding_config())  # C16 sẽ truyền cấu hình của snapshot.
vector = encode_query(encoder, "sách về lịch sử Việt Nam")
```

Truyền truy vấn thô. C11 thêm prefix `query: `, kiểm tra 480 token và tạo vector L2 `float32` 384 chiều. C12 dùng vector để xếp hạng. C16 sẽ ánh xạ `TokenLimitError` thành HTTP 422 `invalid_input` với `field=q`, và `ModelUnavailableError` thành HTTP 503 `service_unavailable` với `module=search`.

Từ thư mục gốc, kiểm thử offline bằng `PYTHONPATH=api python -m pytest api/tests pipeline/tests/test_book_embeddings.py` (PowerShell: đặt `$env:PYTHONPATH = 'api'` trước khi chạy). Cần cài package pipeline, các phụ thuộc API test và FAISS cho bài test tích hợp index C11/C14. Fake backend kiểm tra số token, prefix và batch theo mô phỏng.

```bash
docker compose config --quiet
docker run --rm --network none smartlib-api:c08 pip check
docker run --rm --network none --read-only smartlib-api:c08 python -c "from ai_library.e5_encoder import E5Encoder; from src.services.query_encoder import QueryEncoderProvider; from src.main import app; assert '/api/v1/search' in app.openapi()['paths']"
```

Phần C09 tạo vector sở thích từ 1–3 sách đã có vector C11 được mô tả tại [`documents/C09.md`](documents/C09.md), gồm hàm thuần, loader kiểm tra tính đồng bộ bundle/catalog, unit test và lệnh kiểm tra tích hợp. C09 không triển khai xếp hạng C13 hoặc endpoint C17.

Phần C13 chọn và xếp hạng gợi ý nằm tại [`documents/C13.md`](documents/C13.md): tái sử dụng C09, nạp gói P4 reviewed r8 qua C14/C21 và tính điểm đủ ứng viên bằng FAISS, sau đó lọc/khử trùng tác phẩm rồi lấy top-k. NumPy giữ làm baseline đối chiếu; classroom demo phải bật chủ động, API và lý do gợi ý thuộc C17.

API Recommendation/Similar, helper eligibility dùng chung và hướng dẫn P1 tích hợp Search được mô tả tại [`documents/C17.md`](documents/C17.md). API chỉ trả sách có cả metadata và summary approved trong đúng snapshot; seed chưa đủ approved trả 422 theo xác nhận của Vân/P02, Search do P1 cập nhật trong PR riêng.

Báo cáo chất lượng Recommendation C40 (số liệu tổng hợp phù hợp repo public):
[`documents/C40.md`](documents/C40.md). Điều kiện số học đạt trên bộ test đã
freeze; Vân/P02 chấp nhận có điều kiện protocol ngoại lệ để hoàn thiện báo cáo,
không phải nghiệm thu của nhóm trưởng/nhóm. Không chạy lại metric chính thức.
Nhãn/summary/evidence và gói release đầy đủ giữ nội bộ; cách xin quyền và trạng
thái bàn giao mới nhất nằm trong phần cập nhật bên dưới.

Cập nhật C40: [xác nhận linh hoạt protocol](documents/C40-protocol-addendum.md)
và [trạng thái bàn giao/review báo cáo](documents/C40-handoff.md). Minh chứng
đã upload nội bộ, kiểm tải/hash bằng tài khoản hiện tại; nghiệm thu báo cáo còn chờ.

Kiểm thử biên C23 và bảng bao phủ HTTP, căn cứ contract, fixture tổng hợp cùng kết quả tích hợp snapshot P4 được ghi tại [`documents/C23.md`](documents/C23.md). C23 tái sử dụng C17, không thay thuật toán hoặc contract.

Giao diện gợi ý C27, chế độ Similar tạm, bảo toàn trạng thái/snapshot và cách chạy browser test với API FAISS thật được ghi tại [`documents/C27.md`](documents/C27.md).

C44: [báo cáo hiệu năng Recommendation/Similar](documents/C44.md) và công cụ
`api/scripts/benchmark_recommendation.py` đo Uvicorn/TCP thật, 5 phiên/100 request
sau 10 warm-up mỗi case. Mục tiêu latency đã đạt local trên 289 sách; chưa chốt
N01 đầy đủ vì còn điều kiện 300 sách, VM và P1 test chéo. Không chạy lại metric C40.

C48: [kiểm thử UX Recommendation Mobile/Desktop](documents/C48.md), gồm
Back/Forward, trạng thái lỗi, bug log và checklist P3 test chéo còn mở.

#### Frontend (React + Vite):

```bash
cd web
npm install
npm run dev
# Truy cập tại http://localhost:3000 (đã cấu hình proxy /api/v1 sang localhost:8000)
```

Để kiểm tra khung C04 bằng metadata C02 khi chưa có backend, từ thư mục `web` chạy `npm run dev:demo`. Kiểm tra build bằng `npm run build`. Hướng dẫn route Reader minh họa và vị trí bàn giao P1/P3/P4 nằm trong [`web/README.md`](web/README.md).

---

## 5. Vận hành Pipeline dữ liệu (CLI `ai-library`)

Công cụ dòng lệnh `ai-library` dùng để chuẩn bị, kiểm tra và phát hành các snapshot dữ liệu bất biến:

Catalog mẫu 20 sách được chia sẻ tại `data/raw/sample_batch/catalog.jsonl`.
Importer dùng duy nhất taxonomy chung `data/taxonomy.json` (có thể chỉ định bằng
`--taxonomy` hoặc biến `TAXONOMY_PATH`), không dùng taxonomy riêng trong batch.
Ở giai đoạn metadata, chạy từ thư mục gốc repository:

```bash
python -B -m pip show pydantic click
# Sau khi môi trường đã có dependencies trong pipeline/pyproject.toml:
cd pipeline
python -B -m ai_library.cli import --batch ../data/raw/sample_batch --metadata-only
# Hoặc dùng môi trường Docker đã chuẩn bị:
# docker compose run --rm pipeline import --batch /data/raw/sample_batch --metadata-only
```

`--metadata-only` bỏ qua các chương mẫu cũ; importer hiện chưa sử dụng
`id_registry.json` nên registry cũ không phải căn cứ ánh xạ cho catalog mới.
Không cần thêm chương hoặc toàn văn. Lệnh import chỉ validation/nạp trong bộ nhớ,
in số nhận/hợp lệ/cách ly và trả exit code 1 khi có lỗi hoặc catalog rỗng;
không ghi database hoặc snapshot. Các nguồn `pending` được nhận để phát triển
nội bộ, chưa đồng nghĩa được duyệt phát hành.
Các lệnh build/validate bên dưới hiện còn là khung, chưa tạo hoặc kiểm định
embedding/snapshot thực tế.

```bash
# 1. Nhập và kiểm tra dữ liệu thô
docker compose run --rm pipeline import --batch /data/raw/batch_01

# 2. Xây dựng snapshot (tính vector embedding, tạo SQLite và FAISS)
docker compose run --rm pipeline build --snapshot snapshot-v1

# 3. Kiểm định chất lượng và schema của snapshot
docker compose run --rm pipeline validate --snapshot snapshot-v1

# 4. Kích hoạt snapshot làm bản phục vụ chính thức
docker compose run --rm pipeline activate --snapshot snapshot-v1

# 5. Liệt kê các snapshot hiện có
docker compose run --rm pipeline list-snapshots

# 6. Quay lại (Rollback) snapshot trước đó nếu có sự cố
docker compose run --rm pipeline rollback --snapshot snapshot-v0
```

---

## 6. Tiêu chí nghiệm thu & Ràng buộc an toàn
1. **Ranh giới tính năng:** Tuyệt đối không gọi LLM trong tính năng Tìm kiếm hoặc Gợi ý. LLM chỉ được gọi duy nhất trong RAG QA.
2. **Quyền riêng tư:** Khóa `GEMINI_API_KEY` chỉ lưu ở server, không bao giờ lộ vào bundle client.
3. **Graceful Degradation:** Khi hết hạn mức Gemini API hoặc lỗi kết nối, hệ thống trả về lỗi rõ ràng ở khung QA, trong khi danh mục, tìm kiếm và đọc sách vẫn hoạt động bình thường.

