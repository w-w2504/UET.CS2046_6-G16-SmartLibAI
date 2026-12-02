# Hướng dẫn trình diễn SmartLibAI

Bản demo nội bộ dùng một backend và một snapshot có 306 ấn bản, trong đó 20 tác phẩm có toàn văn. Search và Recommendation dùng E5 offline trên metadata và mô tả. Mục lục và chương đọc sử dụng cùng `snapshot_id`. RAG nằm ngoài phạm vi trình diễn. [Catalog chính](../data/raw/catalog.jsonl) · [Cách build snapshot gộp](../data/README.md#build-snapshot-demo-gộp)

## Chạy bản gộp bằng Docker

Sau khi có snapshot hợp lệ, chạy từ thư mục gốc. Đặt `$snapshotPath` theo thư mục snapshot và `SMARTLIBAI_CORE_MODELS` theo cache E5 đã dùng khi build. Docker volume giữ SQLite trên filesystem Linux của Docker Desktop để các probe readiness tránh chi phí đọc qua Windows bind mount. [Cách build snapshot gộp](../data/README.md#build-snapshot-demo-gộp)

```powershell
$snapshotId = 'local-core-v2'
$snapshotPath = (Resolve-Path "data/snapshots/$snapshotId" -ErrorAction Stop).Path
$env:SMARTLIBAI_CORE_MODELS = (Resolve-Path 'models' -ErrorAction Stop).Path
$snapshotVolume = 'smartlib-core-local-snapshot'
$env:SMARTLIBAI_CORE_SNAPSHOT_VOLUME = $snapshotVolume
$core = @('compose', '-p', 'smartlib-core-local', '-f', 'compose.yaml', '-f', 'compose.core.local.yaml')

docker volume create $snapshotVolume
if ($LASTEXITCODE -ne 0) { throw 'Không tạo được volume snapshot.' }
docker @core --profile tools build api web pipeline
if ($LASTEXITCODE -ne 0) { throw 'Không build được image demo.' }

docker @core run --rm --no-deps --entrypoint python `
  --volume "${snapshotPath}:/snapshot-source:ro" `
  pipeline /app/pipeline/scripts/stage_demo_snapshot.py /snapshot-source $snapshotId
if ($LASTEXITCODE -ne 0) { throw 'Không nạp được snapshot. Kiểm tra log và dùng ID mới cho dữ liệu mới.' }

docker @core run --rm --no-deps pipeline validate --snapshot $snapshotId
if ($LASTEXITCODE -ne 0) { throw 'Không kiểm định được snapshot.' }
docker @core up -d caddy
if ($LASTEXITCODE -ne 0) { throw 'Không khởi động được demo.' }
docker @core run --rm --no-deps pipeline activate --snapshot $snapshotId
if ($LASTEXITCODE -ne 0) { throw 'API chưa xác nhận kích hoạt. Kiểm tra trạng thái và log API.' }
```

Bước nạp kiểm tra bản sao bằng validator của pipeline trước khi công bố thư mục theo ID. Lệnh từ chối ghi đè ID đã có. API gắn volume snapshot chỉ đọc, pipeline có quyền ghi và cả hai dùng chung volume control với khóa vòng đời. Khi chuyển từ cấu hình cũ từng ghi `active.json` trên host, dùng CLI `validate` và `activate` cho ID đã có sẵn trong volume để đăng ký trong volume control mới.

Khi khởi động lại, chạy `docker @core up -d caddy`. Khi đưa bản mới vào, lặp lại nạp, validate và activate với ID mới trong lúc API đang chạy. Dùng `docker @core run --rm --no-deps pipeline rollback --snapshot ID_CU` để quay về ID đã được kiểm định và còn trong volume. Giữ cả volume snapshot và volume control để có thể phục hồi phiên bản trước. [Vòng đời snapshot](../data/README.md#vòng-đời-snapshot)

Sau khi API khởi động và nạp E5, kiểm tra `/api/v1/health` có `catalog_ready`, `search_ready` và `recommend_ready` đều là `true`. Trong cold start, các cờ có thể là `false` trong lúc dữ liệu và encoder đang nạp. Caddy phục vụ HTTPS với CA nội bộ. [SmartLibAI localhost](https://localhost:54466/)

## Luồng trình diễn

1. Mở **Tìm kiếm**, nhập một nhu cầu đọc bằng tiếng Việt. Cho thấy kết quả xếp hạng và thử một bộ lọc tác giả hoặc thể loại.
2. Từ danh mục chọn 1–3 sách làm đầu vào gợi ý. Mở **Gợi ý**, xem lý do của một kết quả và mở chi tiết sách.
3. Bật **Chỉ có toàn văn** trên trang tìm kiếm. Mở một kết quả, chọn mục trong mục lục rồi dùng nút chuyển mục trước hoặc sau. Sách chỉ có mô tả vẫn có trang chi tiết và có thể dùng làm đầu vào gợi ý.

Dữ liệu Reader được dùng theo phạm vi localhost tại Việt Nam ghi trong hồ sơ nguồn. Khi nhóm chọn môi trường khác, đối chiếu phạm vi sử dụng của từng bộ trước khi bàn giao. [Hồ sơ nguồn Reader](../data/archive/input/reader/integrated-20/NOTICE.md)
