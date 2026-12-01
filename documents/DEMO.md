# Hướng dẫn trình diễn SmartLibAI

Bản demo nội bộ dùng một backend và một snapshot có 306 ấn bản, trong đó 20 tác phẩm có toàn văn. Search và Recommendation dùng E5 offline trên metadata và mô tả. Mục lục và chương đọc sử dụng cùng `snapshot_id`. RAG nằm ngoài phạm vi trình diễn. [Catalog chính](../data/raw/catalog.jsonl) · [Cách build snapshot gộp](../data/README.md#build-snapshot-demo-gộp)

## Chạy bản gộp bằng Docker

Sau khi build snapshot, chạy từ thư mục gốc. Đặt `$snapshotId` theo tên thư mục kết quả. Dùng cùng thư mục cache E5 ở bước build và bước chạy. [Cách build snapshot gộp](../data/README.md#build-snapshot-demo-gộp)

```powershell
$snapshotId = 'local-core-v2'
if ($snapshotId -cnotmatch '^[a-z0-9][a-z0-9._-]*$') { throw 'ID snapshot không hợp lệ.' }
$snapshotPath = (Resolve-Path "data/snapshots/$snapshotId" -ErrorAction Stop).Path
$core = @('compose', '-p', 'smartlib-core-local', '-f', 'compose.yaml', '-f', 'compose.core.local.yaml')
docker volume create smartlib-core-local-snapshot
if ($LASTEXITCODE -ne 0) { throw 'Không tạo được volume snapshot.' }
docker run --rm --mount "type=bind,source=$snapshotPath,target=/from,readonly" `
  --mount 'type=volume,source=smartlib-core-local-snapshot,target=/to' `
  alpine:3.20 sh -ec 'test ! -e /to/$1; stage=$(mktemp -d /to/.stage.XXXXXX); if cp /from/catalog.sqlite /from/books.faiss /from/mapping.jsonl /from/manifest.json $stage/ && chmod 755 $stage && mv -T $stage /to/$1; then exit 0; fi; rm -rf -- $stage; exit 1' sh $snapshotId
if ($LASTEXITCODE -ne 0) { throw 'Không nạp được snapshot. Mỗi lần nạp bản mới phải dùng ID mới.' }
New-Item -ItemType Directory -Force openspec/tmp/core-local-control | Out-Null
@{active_snapshot_id = $snapshotId} | ConvertTo-Json | Set-Content -Encoding ascii openspec/tmp/core-local-control/active.json
docker @core up -d --build caddy
```

Lệnh nạp volume chạy một lần cho mỗi ID. Để khởi động lại cùng bản, chạy `docker @core up -d --build caddy`. Khi đổi ID đang chạy, dùng `docker @core restart api` để API nạp lại `active.json`.

Trước khi trình diễn, `/api/v1/health` cần báo `catalog_ready`, `search_ready` và `recommend_ready` là `true`. Docker gắn snapshot ở chế độ chỉ đọc và dùng CA nội bộ của Caddy cho HTTPS. [SmartLibAI localhost](https://localhost:54466/) · [Kiểm chứng Docker và Caddy](../specs/p4/week-03/C46.md#chạy-bản-kiểm-localhost)

## Luồng trình diễn

1. Mở **Tìm kiếm**, nhập một nhu cầu đọc bằng tiếng Việt. Cho thấy kết quả xếp hạng và thử một bộ lọc tác giả hoặc thể loại.
2. Từ danh mục chọn 1–3 sách làm đầu vào gợi ý. Mở **Gợi ý**, xem lý do của một kết quả và mở chi tiết sách.
3. Bật **Chỉ có toàn văn** trên trang tìm kiếm. Mở một kết quả, chọn mục trong mục lục rồi dùng nút chuyển mục trước hoặc sau. Sách chỉ có mô tả vẫn có trang chi tiết và có thể dùng làm đầu vào gợi ý.

Dữ liệu Reader được dùng theo phạm vi localhost tại Việt Nam ghi trong hồ sơ nguồn. Khi nhóm chọn môi trường khác, đối chiếu phạm vi sử dụng của từng bộ trước khi bàn giao. [Hồ sơ nguồn Reader](../data/archive/input/reader/integrated-20/NOTICE.md)
