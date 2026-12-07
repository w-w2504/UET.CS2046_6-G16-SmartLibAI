# Triển khai SmartLibAI

Với corpus Reader/RAG scope10 đã được người dùng nghiệm thu, xem [hồ sơ bàn giao](../data/reader/scope10/README.md) trước khi phân phối hoặc kích hoạt snapshot ngoài localhost. Bản release dùng catalog 306 sách, 10 `work_id` toàn văn và `rag_threshold=-1.0` đúng cấu hình evaluation. Các ví dụ snapshot cũ bên dưới vẫn mô tả quy trình triển khai chung.

Caddy phục vụ React qua HTTPS và chuyển `/api/v1` tới FastAPI. Backend đọc SQLite và FAISS từ snapshot đã kiểm định. Chuẩn bị mã nguồn, snapshot và cache E5 trên máy chạy. Chọn một ID snapshot mới khi thay dữ liệu.

## Chuẩn bị snapshot và E5

- Với PR #44, clean checkout có thể tự build `local-rag-scope10-rc1` từ bốn file Reader v4 trong Git và E5 đúng revision theo [hướng dẫn scope10](../data/reader/scope10/README.md#clean-checkout-route-windows-powershell). Chọn snapshot theo phạm vi sử dụng đã duyệt; việc build thành công không tự cấp quyền phân phối Reader v4 hoặc snapshot. `local-core-v2` và `local-rag-qa-v1` là các ví dụ demo cũ, không phải bản dùng chung cho P1/P2.
- Chép nguyên thư mục snapshot, gồm `catalog.sqlite`, `manifest.json` và tất cả tệp được kê trong manifest. Nếu nhận gói nén, so SHA-256 với giá trị từ bên bàn giao trước khi giải nén.
- Với release scope10, chép thư mục `local-rag-scope10-rc1` từ root bàn giao vào `data/snapshots/` trên máy đích, sau khi kiểm manifest SHA-256 `28388dc76381eb60c1c41ec7c6b1adc95df7bdf8e6127418982b31fdeb82c4ba` và `books.faiss` SHA-256 `4b81b880b957ed8216c00356d002ed9fd484685733820def5af8d740d6ae0870`. Không ghép các file của RC1 cũ có `rag=null` vào bản release. Chỉ bàn giao snapshot theo quyền sử dụng được duyệt.
- Đặt `MODEL_ROOT` trỏ tới thư mục chứa `hub/`. Cache chứa trọng số và tokenizer, được Git bỏ qua. Backend cần E5 để mã hóa truy vấn dù vector sách đã có trong snapshot. [Cấu hình encoder](../pipeline/ai_library/e5_encoder.py)

Trên checkout mới của thành viên, từ thư mục gốc chạy lệnh sau một lần sau khi cài các phụ thuộc embedding trong `.venv`. Model sẽ nằm trong `models/hub/` của dự án.

```powershell
& .\.venv\Scripts\hf.exe download intfloat/multilingual-e5-small `
  --revision fd1525a9fd15316a2d503bf26ab031a61d056e98 `
  --include '*.json' 'model.safetensors' 'sentencepiece.bpe.model' `
  --cache-dir models/hub
```

## Chạy backend local trên Windows

Từ thư mục gốc, chuẩn bị `.venv`, các phụ thuộc API, embedding và snapshot. Có thể dùng cache E5 có sẵn trong tài khoản Windows bằng cách đặt `MODEL_ROOT` thành `$env:USERPROFILE\.cache\huggingface`.

```powershell
$env:PYTHONPATH = "api;pipeline"
$env:MODEL_ROOT = Join-Path $PWD "models"
$env:SMARTLIBAI_LOCAL_CORE = "true"
$env:PUBLIC_ORIGIN = "http://127.0.0.1:8000"
$env:SNAPSHOT_ROOT = Join-Path $PWD "data\snapshots"
$env:CONTROL_ROOT = Join-Path $PWD "data\control\native-local"
& .\.venv\Scripts\python.exe -m uvicorn src.main:app --app-dir api --host 127.0.0.1 --port 8000
```

Để chọn snapshot mặc định trên máy mới, dùng CLI `validate` và `activate` khi API đang chạy. Có thể gửi `snapshot_id` trực tiếp khi thử một phiên bản cụ thể. [Chạy local và thử RAG](../README.md#cấu-hình-libby-rag-với-gemini)

### Tệp local và kết nối bên ngoài

- Khi chạy từ gốc repo, API đọc `.env` tại đó. Cấu hình local mặc định trong README đặt model, snapshot và control trong repo. Có thể trỏ các thư mục này sang vị trí khác qua biến môi trường. Trong Docker, `/models` và `/data` là đường dẫn bên trong container, được gắn từ host hoặc volume.
- Cài dependencies và tải E5 lần đầu cần truy cập các kho gói và Hugging Face. Backend nạp E5 từ cache local. RAG gửi câu hỏi và các đoạn dẫn chứng đã chọn tới Gemini qua `LLM_BASE_URL`. Câu hỏi trực tiếp về tác giả và mô tả dùng SQLite.
- Trình duyệt mở trang ngoài khi người đọc bấm liên kết ghi nguồn. Frontend lấy ảnh bìa từ đường dẫn `/covers/`.

## Chạy Docker trên localhost

Dùng Docker Desktop ở chế độ Linux containers. Đặt cache đúng nơi dùng trong bước build snapshot. Chạy từ thư mục gốc có `compose.core.local.yaml`.

```powershell
$snapshotId = 'local-core-v2'
$snapshotPath = (Resolve-Path "data/snapshots/$snapshotId" -ErrorAction Stop).Path
$env:SMARTLIBAI_CORE_MODELS = (Resolve-Path 'models' -ErrorAction Stop).Path
$env:SMARTLIBAI_CORE_SNAPSHOT_VOLUME = 'smartlib-core-local-snapshot'
$core = @('compose', '-p', 'smartlib-core-local', '-f', 'compose.yaml', '-f', 'compose.core.local.yaml')

docker volume create $env:SMARTLIBAI_CORE_SNAPSHOT_VOLUME
docker @core config --quiet
docker @core --profile tools build api web pipeline
docker @core run --rm --no-deps --entrypoint python `
  --volume "${snapshotPath}:/snapshot-source:ro" `
  pipeline /app/pipeline/scripts/stage_demo_snapshot.py /snapshot-source $snapshotId
docker @core run --rm --no-deps pipeline validate --snapshot $snapshotId
docker @core up -d caddy
docker @core run --rm --no-deps pipeline activate --snapshot $snapshotId
```

Chạy từng lệnh và dừng khi một lệnh lỗi. Nếu đã nạp ID này, tiếp tục từ bước `validate`. API đọc snapshot qua volume chỉ đọc. Pipeline ghi snapshot mới và dùng chung volume control với API. Với bản cũ từng ghi `active.json` trên host, chạy `validate` và `activate` để chuyển sang volume control mới. Log Caddy nằm trong `data/logs/core-local-caddy/`.

Caddy tạo CA nội bộ khi chạy lần đầu. Dùng CA từ chính container để kiểm tra HTTPS. [SmartLibAI localhost](https://localhost:54466/)

```powershell
docker @core cp caddy:/data/caddy/pki/authorities/local/root.crt caddy-local-ca.crt
curl.exe --cacert caddy-local-ca.crt https://localhost:54466/api/v1/health
```

## Deploy lên VM công khai

1. Chuẩn bị VM Linux, Docker Engine và Compose. Trỏ bản ghi A của tên miền tới IP ngoài của VM. Cho Caddy nhận kết nối TCP 80 và 443. FastAPI dùng mạng nội bộ Compose. [Docker Engine trên Ubuntu](https://docs.docker.com/engine/install/ubuntu/) · [HTTPS tự động của Caddy](https://caddyserver.com/docs/automatic-https)
2. Checkout phiên bản phát hành đã duyệt, ưu tiên bản từ PR #38 trở đi có cơ chế kích hoạt xác nhận bằng API. Từ thư mục gốc trên VM, tạo `.env` theo mẫu và điền `PUBLIC_HOSTNAME`, `PUBLIC_ORIGIN` (gồm `https://`) và `ACME_EMAIL`. Để trống `GEMINI_API_KEY` khi chỉ triển khai Catalog, Search, Gợi ý và Reader. [.env.example](../.env.example)
3. Chép snapshot đã kiểm hash vào `data/snapshots/<id>/`. Chuẩn bị cache tại `models/hub/`. Compose mount cả hai vùng dữ liệu chỉ đọc cho API.

```sh
sudo docker compose config --quiet
sudo docker compose --profile tools build api web pipeline
mkdir -p models
api_image=$(sudo docker compose config --images api)
sudo docker run --rm --entrypoint python \
  --mount "type=bind,source=$PWD/models,target=/models" "$api_image" \
  -c 'from huggingface_hub import snapshot_download; snapshot_download(repo_id="intfloat/multilingual-e5-small", revision="fd1525a9fd15316a2d503bf26ab031a61d056e98", cache_dir="/models/hub", allow_patterns=["*.json", "model.safetensors", "sentencepiece.bpe.model"])'
```

4. Kiểm định snapshot, khởi động dịch vụ rồi kích hoạt. Đặt giá trị `snapshot` đúng theo bản đã nạp. Dừng nếu một lệnh báo lỗi.

```sh
snapshot=public-v1
sudo docker compose run --rm --no-deps pipeline validate --snapshot "$snapshot"
sudo docker compose up -d --no-build caddy
sudo docker compose run --rm --no-deps pipeline activate --snapshot "$snapshot"
sudo docker compose ps -a
```

5. Mở website qua tên miền và kiểm `/api/v1/health` có đúng `snapshot_id`. Chờ Catalog, Search và Gợi ý báo ready. Thử `/api/v1/books?limit=1`, một truy vấn Search, một lượt Gợi ý và mở một chương Reader từ kết quả. Container build web thoát mã 0 sau khi ghi tệp tĩnh.

## Cập nhật và khôi phục

- **Cập nhật mã.** Build lại image bị ảnh hưởng và chạy `docker compose up -d caddy` từ phiên bản đã duyệt.
- **Cập nhật dữ liệu.** Giữ snapshot cũ, nạp thư mục ID mới, rồi chạy `validate` và `activate`. Kiểm health và tính năng trên ID mới.
- **Quay lại.** Dùng `docker compose run --rm --no-deps pipeline rollback --snapshot <id-cũ>` với snapshot đã kiểm định. Nếu API chờ quá hạn, kiểm `active.json` và `activation_result.json` trong thư mục control trước khi gọi lại.
- **Sao lưu.** Giữ mã phiên bản, cấu hình, snapshot, manifest và metadata control cần cho khôi phục. Lưu khóa và thông tin bí mật ở kho riêng. Khi restore, kiểm hash trước khi nạp, rồi lặp lại kiểm tra health và các tính năng.
- **Tra lỗi.** Nếu HTTPS lỗi, kiểm DNS, IP, cổng và `docker compose logs --tail 60 caddy`. Nếu health trả 200 nhưng danh mục trả 503, kiểm snapshot active, manifest và log API. Nếu riêng Search chưa ready, kiểm cache E5 và revision.
