# SmartLibAI

SmartLibAI là thư viện sách tiếng Việt cho đồ án Trí tuệ nhân tạo tại UET. Người đọc có thể tìm sách theo từ khóa hoặc mô tả nhu cầu, khám phá tác phẩm tương tự, đọc toàn văn và hỏi Libby về cuốn đang đọc.

## Demo

[Mở SmartLibAI](https://smartlibai.duckdns.org/). Bản demo hiện phục vụ snapshot `public-v2` với **306 ấn bản** và **10 tác phẩm có toàn văn**.

Video demo trên YouTube sẽ được bổ sung.

## Tính năng

- **Tìm kiếm theo từ khóa và ngữ nghĩa.** Backend dùng BM25 và E5 + FAISS, gộp thứ hạng bằng Reciprocal Rank Fusion (RRF). Người đọc có thể lọc theo tác giả, thể loại và tình trạng toàn văn.
- **Gợi ý sách.** Trang Khám phá ưu tiên kết quả gợi ý theo tối đa ba tác phẩm yêu thích gần nhất. Trang chi tiết có kệ Sách tương tự.
- **Đọc sách và quản lý tủ sách.** Reader hỗ trợ mục lục, chuyển chương, đánh dấu và ghi chú. Tủ sách lưu sách đã lưu, sách yêu thích và lịch sử đọc trong trình duyệt.
- **Hỏi đáp có dẫn chứng.** Libby tìm đoạn trong đúng ấn bản và snapshot đang đọc. Dẫn chứng mở về chương hoặc thông tin sách đã duyệt.

## Chạy local trên Windows

Chạy các lệnh trong PowerShell tại thư mục gốc repo. Dùng Python 3.13 theo CI và Node.js 22 theo cấu hình build web. Các lệnh dưới đây dùng snapshot 300 ấn bản tương thích với nhánh `main`.

### 1. Cài phụ thuộc

Khi cài PyICU từ mã nguồn, máy cần trình biên dịch C++ và thư viện ICU. Nếu Windows chưa có các phụ thuộc này, dùng [luồng Docker trên localhost](documents/DEPLOY.md#chạy-docker-trên-localhost). [Hướng dẫn cài PyICU](https://pypi.org/project/pyicu/#installing-pyicu)

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r api/requirements.txt -r pipeline/requirements-embedding.txt
npm --prefix web ci
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

### 2. Chuẩn bị snapshot và model

Nhận `smartlibai-public-rag-scope10-v1.zip` từ gói bàn giao của nhóm. Kiểm SHA-256 của ZIP, rồi chép thư mục `public-rag-scope10-v1/` vào `data/snapshots/`. Sau khi chép, tệp manifest nằm tại `data/snapshots/public-rag-scope10-v1/manifest.json`.

```powershell
Get-FileHash -Algorithm SHA256 .\smartlibai-public-rag-scope10-v1.zip
```

SHA-256 của gói `smartlibai-public-rag-scope10-v1.zip` là `1bd2819734c954237608364537ba5100818c9054b95dc0f404f9e9d9304f80cf`. Tải đúng revision của E5 vào `models/hub/` theo [hướng dẫn chuẩn bị dữ liệu và E5](documents/DEPLOY.md#chuẩn-bị-snapshot-và-e5).

### Cấu hình Libby (RAG với Gemini)

Đặt các giá trị sau trong `.env` khi chạy trực tiếp trên Windows. Các giá trị Gemini đã có trong [`.env.example`](.env.example). Điền `GEMINI_API_KEY` nếu cần thử Libby. Khi để trống khóa, danh mục, Tìm kiếm, Gợi ý và Reader vẫn chạy.

```dotenv
PUBLIC_ORIGIN=http://localhost:3000
SMARTLIBAI_LOCAL_CORE=false
SNAPSHOT_ROOT=./data/snapshots
CONTROL_ROOT=./data/control/native-local
MODEL_ROOT=./models
```

### 3. Khởi động và kiểm tra

Chạy FastAPI trong terminal thứ nhất.

```powershell
$env:PYTHONPATH = "api;pipeline"
.\.venv\Scripts\python.exe -m uvicorn src.main:app --app-dir api --host 127.0.0.1 --port 8000
```

Chạy Vite trong terminal thứ hai.

```powershell
npm --prefix web run dev -- --strictPort
```

Khi API đã lắng nghe, dùng terminal thứ ba để kiểm định và kích hoạt snapshot. Chạy từng lệnh và tiếp tục khi lệnh trước thành công.

```powershell
$env:PYTHONPATH = "api;pipeline"
$env:SNAPSHOT_ROOT = "$PWD\data\snapshots"
$env:CONTROL_ROOT = "$PWD\data\control\native-local"
.\.venv\Scripts\python.exe -X utf8 -m ai_library.cli validate --snapshot public-rag-scope10-v1
.\.venv\Scripts\python.exe -X utf8 -m ai_library.cli activate --snapshot public-rag-scope10-v1
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health |
  Select-Object snapshot_id, catalog_ready, search_ready, recommend_ready, rag_ready
```

Mở [SmartLibAI trên localhost](http://localhost:3000/). Kết quả mong đợi là `snapshot_id` bằng `public-rag-scope10-v1` và ba cờ Catalog, Search, Gợi ý bằng `True`. Kiểm `rag_ready` trước khi thử hỏi Libby. Xem [triển khai Docker, VM và rollback](documents/DEPLOY.md) để vận hành ngoài luồng chạy nhanh này.

## Kiến trúc và cấu trúc repo

### Kiến trúc hệ thống

```mermaid
flowchart TB
    READER(["Người đọc"])
    WEB["web/ · React<br/>Khám phá, Tủ sách, Reader và Libby"]
    STATE[("Trình duyệt · localStorage<br/>Yêu thích, sách đã lưu và lịch sử đọc")]
    CADDY["VM · Docker Compose + Caddy<br/>HTTPS, tài nguyên web đã build và /api/v1"]

    subgraph API["api/ · FastAPI và dịch vụ AI trong cùng một worker"]
        direction TB
        ROUTES["Kiểm tra yêu cầu và chọn snapshot"]
        CATALOG["Danh mục và Reader<br/>Đọc SQLite"]
        SEARCH["Tìm kiếm hybrid<br/>BM25 + E5/FAISS → RRF"]
        RECO["Gợi ý theo sở thích<br/>So khớp vector sách"]
        QA["Libby · tìm đoạn, tạo ngữ cảnh<br/>và kiểm chứng dẫn chứng"]
        ROUTES --> CATALOG & SEARCH & RECO & QA
    end

    SNAP[("data/snapshots/ · snapshot bất biến<br/>SQLite, FAISS sách, FAISS đoạn theo book_id<br/>Manifest, mapping và SHA-256")]
    CONTROL["data/control/ · con trỏ active<br/>và yêu cầu chuyển snapshot"]
    E5["models/hub/ · E5 Small<br/>Mã hóa truy vấn cho Search và Libby"]
    GEMINI["Gemini Developer API"]

    subgraph PIPELINE["pipeline/ · xử lý ngoài luồng request"]
        direction LR
        SOURCE["Catalog, taxonomy và chương đã duyệt"]
        BUILD["Nhập, làm sạch, chia chunk và tạo vector E5"]
        VALIDATE["Đóng gói và kiểm định snapshot"]
        SOURCE --> BUILD --> VALIDATE
    end

    READER --> WEB
    WEB <--> STATE
    WEB -->|"HTTPS cùng origin"| CADDY --> ROUTES
    CATALOG & SEARCH & RECO & QA --> SNAP
    SEARCH & QA --> E5
    QA <-->|"Ngữ cảnh và đáp án"| GEMINI
    ROUTES -.->|"Chọn bản active"| CONTROL
    VALIDATE -->|"Ghi thư mục phiên bản mới"| SNAP
    VALIDATE -.->|"Yêu cầu activate hoặc rollback"| CONTROL

    classDef client fill:#ecf4ff,stroke:#7ba2d4,color:#172f43
    classDef service fill:#fff6df,stroke:#c8ac55,color:#172f43
    classDef data fill:#eaf4ed,stroke:#77a58c,color:#172f43
    classDef pipeline fill:#f0eafa,stroke:#a68bcc,color:#172f43
    classDef external fill:#fcf0ec,stroke:#c99c91,color:#172f43
    class WEB,STATE client
    class CADDY,ROUTES,CATALOG,SEARCH,RECO,QA service
    class SNAP,CONTROL,E5 data
    class SOURCE,BUILD,VALIDATE pipeline
    class GEMINI external
```

Khi phát hành, CLI ghi yêu cầu chuyển phiên bản và API nạp thử bộ dữ liệu trước khi cập nhật `active.json`. Mỗi lượt đọc, tìm kiếm, gợi ý và hỏi đáp dùng snapshot đã chọn cho đến khi hoàn tất.

### Cấu trúc thư mục

Cây liệt kê mã nguồn, dữ liệu, tài nguyên, tài liệu và kiểm thử của dự án.

Các thư mục kiểm thử, ảnh bìa, dữ liệu mẫu và bộ dữ liệu đánh giá được liệt kê ở cấp thư mục.

<details>
<summary>Xem cây thư mục</summary>

```text
SmartLibAI/
├── api/                                   # Backend FastAPI.
│   ├── src/
│   │   ├── middleware/
│   │   │   ├── contract.py
│   │   │   ├── qa_deadline.py
│   │   │   ├── recommendation_deadline.py
│   │   │   ├── request_id.py
│   │   │   └── search_deadline.py
│   │   ├── routes/                        # Các endpoint HTTP.
│   │   │   ├── books.py
│   │   │   ├── contract.py
│   │   │   ├── health.py
│   │   │   ├── qa.py
│   │   │   ├── reader.py
│   │   │   ├── recommend.py
│   │   │   └── search.py
│   │   ├── schemas/                       # Kiểu dữ liệu yêu cầu và phản hồi API.
│   │   │   ├── __init__.py
│   │   │   ├── catalog.py
│   │   │   ├── common.py
│   │   │   ├── health.py
│   │   │   ├── qa.py
│   │   │   ├── reader.py
│   │   │   ├── recommend.py
│   │   │   └── search.py
│   │   ├── services/                      # Logic đọc dữ liệu, tìm kiếm, gợi ý và hỏi đáp.
│   │   │   ├── catalog.py                 # Đọc danh mục và chương sách từ SQLite.
│   │   │   ├── catalog_http.py
│   │   │   ├── eligibility.py
│   │   │   ├── gemini_adapter.py          # Gọi Gemini và kiểm tra cấu trúc phản hồi.
│   │   │   ├── preference.py
│   │   │   ├── preference_source.py
│   │   │   ├── query_encoder.py           # Mã hóa truy vấn bằng E5.
│   │   │   ├── rag_prompt.py
│   │   │   ├── rag_qa.py                  # Điều phối hỏi đáp Libby và kiểm tra dẫn chứng.
│   │   │   ├── rag_retrieval.py           # Tìm các đoạn liên quan trong sách đang đọc.
│   │   │   ├── rag_vi_v1.txt
│   │   │   ├── recommendation.py
│   │   │   ├── recommendation_faiss.py
│   │   │   ├── recommendation_reasons.py
│   │   │   ├── recommendation_response.py
│   │   │   ├── recommendation_service.py  # Điều phối gợi ý sách từ sở thích.
│   │   │   ├── recommendation_snapshot.py
│   │   │   ├── search.py                  # Điều phối tìm kiếm sách.
│   │   │   ├── search_ranking.py          # Xếp hạng BM25 và hợp nhất kết quả bằng RRF.
│   │   │   ├── snapshot.py
│   │   │   └── snapshot_activation.py
│   │   ├── __init__.py
│   │   ├── config.py
│   │   └── main.py                        # Khởi tạo ứng dụng FastAPI.
│   ├── tests/                             # Kiểm thử backend.
│   ├── requirements-catalog.txt
│   ├── requirements-contract.txt
│   └── requirements.txt
├── contracts/                             # Hợp đồng dữ liệu giữa backend và frontend.
│   ├── fixtures/                          # Mẫu phản hồi để đối chiếu hợp đồng API.
│   ├── openapi.json                       # Định nghĩa endpoint và cấu trúc dữ liệu API.
│   └── README.md
├── data/                                  # Đầu vào và dữ liệu phục vụ ứng dụng.
│   ├── control/                           # Ghi ID snapshot đang dùng và yêu cầu chuyển bản.
│   ├── raw/
│   │   ├── sample_batch/                  # Lô dữ liệu mẫu.
│   │   └── catalog.jsonl                  # Danh mục sách.
│   ├── reader/                            # Hồ sơ nguồn và cách khôi phục dữ liệu Reader.
│   │   └── scope10/                       # Hồ sơ nguồn của bộ 10 tác phẩm toàn văn.
│   ├── reports/
│   ├── snapshots/                         # Nơi đặt snapshot để API nạp.
│   ├── README.md
│   └── taxonomy.json                      # Mã và nhãn thể loại, chủ đề.
├── documents/                             # Đặc tả và hướng dẫn triển khai.
│   ├── DEPLOY.md                          # Cách triển khai, cập nhật và khôi phục hệ thống.
│   └── SPEC.md                            # Đặc tả hệ thống và hành vi các tính năng.
├── evaluation/                            # Kết quả đánh giá tìm kiếm, gợi ý và hỏi đáp.
│   ├── search/                            # Bộ dữ liệu đánh giá tìm kiếm.
│   ├── RAG.md
│   ├── RECOMMENDATION.md
│   └── SEMANTIC_SEARCH.md
├── models/                                # Bộ nhớ đệm mô hình, được tạo khi chuẩn bị dữ liệu.
│   └── hub/                               # Chứa trọng số và tokenizer của E5.
├── pipeline/                              # Xử lý dữ liệu và dựng snapshot.
│   ├── ai_library/
│   │   ├── __init__.py
│   │   ├── book_embeddings.py             # Tạo vector E5 cho sách.
│   │   ├── book_index.py                  # Dựng chỉ mục FAISS cấp sách.
│   │   ├── c11_bundle.py
│   │   ├── catalog_sqlite.py
│   │   ├── classroom_demo.py
│   │   ├── cli.py
│   │   ├── collation.py
│   │   ├── e5_encoder.py
│   │   ├── importer.py                    # Kiểm tra dữ liệu đầu vào.
│   │   ├── public_snapshot.py             # Đóng gói snapshot để phát hành.
│   │   ├── rag_snapshot.py                # Đóng gói đoạn văn và chỉ mục cho Libby.
│   │   ├── reader_snapshot.py
│   │   ├── schema.py
│   │   ├── snapshot_control.py
│   │   ├── snapshot_operations.py
│   │   ├── snapshot_validation.py         # Kiểm định snapshot và các tệp dữ liệu.
│   │   └── text_utils.py                  # Chuẩn hóa văn bản và chia chương thành đoạn.
│   ├── tests/                             # Kiểm thử pipeline.
│   ├── pyproject.toml
│   ├── README.md
│   ├── requirements-embedding.txt
│   └── requirements.txt
├── web/                                   # Giao diện React.
│   ├── public/
│   │   └── covers/                        # Ảnh bìa sách.
│   ├── src/
│   │   ├── components/                    # Thành phần giao diện dùng chung.
│   │   │   ├── BookCard.tsx
│   │   │   ├── BookCover.tsx
│   │   │   ├── BookOpeningTransition.tsx
│   │   │   ├── DemoPanel.tsx
│   │   │   ├── ExploreBookCard.tsx
│   │   │   ├── ExploreSearchControls.tsx
│   │   │   ├── Header.tsx
│   │   │   ├── ReaderAnnotations.tsx
│   │   │   ├── ReaderAssistantPanel.tsx
│   │   │   ├── ReaderRibbon.tsx
│   │   │   ├── SimilarBookshelf.tsx
│   │   │   └── ui.tsx
│   │   ├── data/                          # Dữ liệu ánh xạ ảnh bìa.
│   │   ├── fixtures/                      # Dữ liệu mẫu cho frontend.
│   │   ├── pages/                         # Các màn hình của ứng dụng.
│   │   │   ├── BookshelfPage.tsx          # Tủ sách cá nhân và lịch sử đọc.
│   │   │   ├── DetailPage.tsx             # Chi tiết sách và gợi ý sách tương tự.
│   │   │   ├── ExplorePage.tsx            # Trang Khám phá sách.
│   │   │   ├── ReaderPage.tsx             # Trang đọc sách, mục lục và Libby.
│   │   │   └── SearchPage.tsx             # Trang kết quả tìm kiếm.
│   │   ├── services/                      # Gọi API và lưu trạng thái trình duyệt.
│   │   │   ├── apiClient.ts
│   │   │   ├── bookVisibility.ts
│   │   │   ├── c02Catalog.ts
│   │   │   ├── catalogParser.ts
│   │   │   ├── demo.ts
│   │   │   ├── demoTypes.ts
│   │   │   ├── exploreCatalog.ts
│   │   │   ├── exploreNavigation.ts
│   │   │   ├── libraryStorage.ts
│   │   │   ├── navigation.ts
│   │   │   ├── preferenceSelection.ts
│   │   │   ├── readerClient.ts
│   │   │   ├── readerJournal.ts
│   │   │   ├── readingPosition.ts
│   │   │   ├── recommendationClient.ts
│   │   │   ├── tabStorage.ts
│   │   │   ├── taxonomy.ts
│   │   │   ├── useReaderPagination.ts
│   │   │   ├── useReaderPrefetch.ts
│   │   │   ├── useReaderProgress.ts
│   │   │   └── useReaderQA.ts
│   │   ├── styles/
│   │   │   ├── bookshelf.css
│   │   │   ├── explore.css
│   │   │   ├── index.css
│   │   │   ├── reader-assistant.css
│   │   │   ├── reader-journal.css
│   │   │   ├── reader.css
│   │   │   └── similar-books.css
│   │   ├── types/
│   │   │   ├── generated/
│   │   │   │   └── api.ts
│   │   │   └── api.ts
│   │   ├── App.tsx                        # Điều hướng và kết nối các màn hình.
│   │   ├── main.tsx
│   │   └── vite-env.d.ts
│   ├── tests/                             # Kiểm thử giao diện và luồng người dùng.
│   ├── BOOK_VISIBILITY.md
│   ├── index.html
│   ├── package-lock.json
│   ├── package.json
│   └── README.md
└── README.md
```

</details>

## Kiểm thử và đánh giá

Chạy từ thư mục gốc repo sau khi cài phụ thuộc.

```powershell
$env:PYTHONPATH = "api;pipeline;pipeline/scripts"
.\.venv\Scripts\python.exe -m pytest api/tests pipeline/tests
npm --prefix web run build
docker compose config --quiet
```

Các kết quả dưới đây được ghi trên bộ Scope10 dùng cho đánh giá, snapshot `local-rag-scope10-rc1`.

| Phân hệ | Kết quả đã ghi | Báo cáo |
| --- | --- | --- |
| Tìm kiếm | TEST v3 có 30 truy vấn. Điểm nDCG@10 trên thang 100 của Hybrid là **89,97** theo số tổng hợp chấm tay. BM25 đạt **86,19** và E5 + FAISS đạt **85,48**  | [Tìm kiếm](evaluation/SEMANTIC_SEARCH.md#điểm-xếp-hạng-trên-thang-100) |
| Gợi ý | TEST có 12 kịch bản. E5/FAISS đạt P@5 **0,916667** và nDCG@5 **0,769123**. Báo cáo ghi rõ điều kiện tái sử dụng tập TEST. | [Gợi ý](evaluation/RECOMMENDATION.md) |
| RAG | TEST có 18 câu. Cấu trúc dẫn chứng hợp lệ **3/3**, nhận định được nguồn hỗ trợ **6/6**, từ chối nhầm **3/6** câu có căn cứ. | [RAG](evaluation/RAG.md) |

## Tài liệu và nguồn dữ liệu

- Yêu cầu, luồng nghiệp vụ và tiêu chí nghiệm thu. [Đặc tả hệ thống](documents/SPEC.md)
- Docker Compose, VM, CI/CD, sao lưu và rollback. [Hướng dẫn triển khai](documents/DEPLOY.md)
- Đầu vào, gói snapshot và cách tái tạo Scope10. [Dữ liệu](data/README.md) · [Quy trình dựng dữ liệu](pipeline/README.md)
- Hợp đồng API và dữ liệu kiểm thử. [OpenAPI và contract](contracts/README.md)
- Nguồn toàn văn, ghi công và phạm vi sử dụng. [Thông báo nguồn Scope10](data/reader/scope10/NOTICE.md)
