# Scope10: dữ liệu, quyền sử dụng và khôi phục

Snapshot runtime cuối là `data/snapshots/local-rag-scope10-rc1/` trên máy vận hành. Nó được Git ignore và không nằm trong clean checkout. Manifest SHA-256 của bản đã đánh giá là `28388dc76381eb60c1c41ec7c6b1adc95df7bdf8e6127418982b31fdeb82c4ba`; [checksums.json](checksums.json) khóa 14 payload. Bản này có 306 sách, 306 vector sách E5 384 chiều, 10 tác phẩm toàn văn, 94 mục đọc, 1.385 chunk và 10 index đoạn. Không thay manifest hoặc payload để khớp một bản dựng khác.

## Nguồn Reader v4 để dựng lại

Reader v4 là **input của quy trình rebuild**, không phải snapshot được API phục vụ. Bốn file `books.faiss`, `catalog.sqlite`, `manifest.json`, `mapping.jsonl` đã được đối chiếu 4/4 với mục `reader_v4` trong `checksums.json`. Manifest của Reader v4 có SHA-256 `973b600fd33086dcc6a4f629a7aacafdac0370462c3ef4da26a1cf0528d79332`.

Nguồn này được giữ ngoài repository trong archive nội bộ `SmartLibAI-Final-Archive-20261207/baseline-HEAD-6fdbea4.zip`, theo đường dẫn gốc `data/snapshots/local-reader-scope10-v4/`. `file-manifest.json` và `SHA256SUMS.txt` nằm cạnh ZIP trong archive do nhóm quản lý. Người cần dựng lại phải xin quyền từ nhóm và giải nén vào **thư mục riêng ngoài checkout**, giữ nguyên tên bốn file. Ví dụ PowerShell sau dùng đường dẫn do nhóm cấp:

```powershell
$archiveZip = '<duong-dan-archive>/baseline-HEAD-6fdbea4.zip'
$restoreRoot = '<thu-muc-khoi-phuc-rieng>'
New-Item -ItemType Directory -Force $restoreRoot | Out-Null
tar -xf $archiveZip -C $restoreRoot `
  data/snapshots/local-reader-scope10-v4/books.faiss `
  data/snapshots/local-reader-scope10-v4/catalog.sqlite `
  data/snapshots/local-reader-scope10-v4/manifest.json `
  data/snapshots/local-reader-scope10-v4/mapping.jsonl
$readerV4 = Join-Path $restoreRoot 'data/snapshots/local-reader-scope10-v4'
```

Đặt cache `intfloat/multilingual-e5-small` ở revision `fd1525a9fd15316a2d503bf26ab031a61d056e98`. Từ gốc repo, dùng đường dẫn `$readerV4` đã đặt ở trên và chọn thư mục đầu ra mới.

```powershell
$env:PYTHONPATH = "api;pipeline"
$runRoot = Join-Path $PWD 'data/reports/rag/scope10-rebuild'
.\.venv\Scripts\python.exe -B -u pipeline/scripts/rebuild_scope10_from_handoff.py `
  --reader-v4 $readerV4 --output-root "$runRoot/snapshots" `
  --work-root "$runRoot/work" --tokenizer-cache models/hub
```

Script xác minh nguồn, dùng lại FAISS của 306 sách và dựng FAISS theo chunk cho RAG. Thư mục nguồn phải tên `local-reader-scope10-v4` theo manifest. Kết quả cần có `release_file_hash_mismatches: []` để đối chiếu đúng 14 payload của bản đánh giá. Hash manifest có thể khác do metadata của lần build.

Kiểm thử truy xuất theo chương và offset dẫn chứng bằng E5 trên máy.

```powershell
.\.venv\Scripts\python.exe -B pipeline/scripts/verify_scope10_rag.py `
  --snapshot "$runRoot/snapshots/local-rag-scope10-rc1" `
  --report "$runRoot/retrieval.json" --tokenizer-cache models/hub
```

Sau khi xác minh, chép nguyên thư mục `local-rag-scope10-rc1` vào `data/snapshots/` nếu chưa có bản cùng ID ở đó.

## Provenance và evidence

[NOTICE.md](NOTICE.md) và [provenance.json](provenance.json) ghi nguồn, attribution, tình trạng quyền và giới hạn phân phối. Chúng không cấp thêm quyền đưa toàn văn hoặc snapshot lên GitHub. `checksums.json` là index toàn vẹn cho Reader v4 và release Scope10.

`public-evidence.json` và `validation.json` là hồ sơ nghiệm thu lịch sử, không phải input runtime hoặc rebuild; bản gốc theo đúng tên cũ nằm trong archive nội bộ nêu trên. Hash của các hồ sơ gốc và private RAG evidence phải được kiểm theo manifest archive. Các file RAG chứa quote riêng tư không nằm trong Git và không được suy đoán là có trong ZIP công khai.

API chỉ phục vụ snapshot Scope10 đã được nạp và kích hoạt. Xem [DEPLOY](../../../documents/DEPLOY.md) để validate, activate, rollback và triển khai; xem [báo cáo RAG](../../../evaluation/RAG.md) cho protocol, kết quả và giới hạn.
