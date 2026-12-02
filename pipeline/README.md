# SmartLibAI Pipeline

Gói `smartlib-pipeline` cung cấp CLI `ai-library` và module encoder dùng chung `ai_library.e5_encoder`. Từ thư mục gốc, cài package với `python -m pip install -e ./pipeline`. Các phụ thuộc để chạy E5 CPU nằm trong `pipeline/requirements-embedding.txt`.

## Chia chunk cho RAG

`ai_library.text_utils.chunk_chapter` nhận nguyên văn chương NFC đã chuẩn hóa và các đoạn theo `order_no`, ghép bằng hai LF. Mỗi đoạn cung cấp `text`, `order_no`, `char_start`, `char_end`; offset là Unicode code point. Hàm không sửa nguồn. Dữ liệu sai offset, thứ tự hoặc chưa chuẩn hóa bị từ chối.

```python
from pathlib import Path
from ai_library.text_utils import TextTokenizerHelper, chunk_chapter

# Chuẩn bị cache tokenizer đúng revision E5 của dự án trước bước này.
# Chỉ nạp tokenizer từ cache, không tải model weights hoặc gọi Gemini.
tokenizer = TextTokenizerHelper.from_pretrained(cache_dir=Path("models/hub"))
chunks = chunk_chapter(
    book_id, chapter_id, chapter_text, paragraphs,
    tokenizer_helper=tokenizer,
)
```

Hàm đếm tối đa 400 token nội dung, 480 token sau `passage: ` và special tokens, overlap tối đa 60 token bằng câu/đoạn hoàn chỉnh. Câu quá dài được tách ở ranh giới ký tự từ fast-tokenizer offset mapping; mảnh câu không dùng làm overlap. Không cộng số token các đoạn để suy ra số token chuỗi ghép và không dùng ước lượng theo từ.

Kết quả giữ `chunk_id` xác định, `book_id`, `chapter_id`, phạm vi đoạn/ký tự, `text`, SHA-256 và `token_count` của chuỗi encoder đầy đủ. `validate_chapter_chunks` kiểm lại giới hạn, liên kết, lát cắt, hash, bao phủ và overlap. Chưa có tokenizer thật thì hàm báo lỗi rõ ràng. Tokenizer đã nạp sẵn có thể truyền qua `TextTokenizerHelper(tokenizer)`.

Để kiểm toàn văn trong một snapshot mà không sửa SQLite hoặc phát hành snapshot mới:

```sh
python -m pip install 'transformers==4.57.6'
hf download intfloat/multilingual-e5-small \
  --revision fd1525a9fd15316a2d503bf26ab031a61d056e98 \
  --include config.json tokenizer.json tokenizer_config.json special_tokens_map.json \
  --cache-dir models/hub
PYTHONPATH=api:pipeline python pipeline/scripts/verify_chunking.py \
  --snapshot data/demo/reader/reader-demo-v1 --cache-dir models/hub
```

Lệnh `hf download` chỉ chuẩn bị file tokenizer ở máy có mạng; bước kiểm chạy từ cache. Kiểm thử trong `tests/test_chunking.py` dùng tokenizer tự viết, không tải model qua mạng. Lệnh kiểm trên kiểm riêng với tokenizer E5 thật và dữ liệu snapshot. Bước này chỉ chia và kiểm chunk; embedding, FAISS, xuất bản snapshot RAG và UI hỏi đáp được triển khai riêng.

## Build snapshot RAG local

Chuẩn bị snapshot core và cache E5 theo hướng dẫn triển khai. Từ gốc repo, dùng hai đường dẫn đầu ra mới cho mỗi lần build. [Chuẩn bị snapshot và E5](../documents/DEPLOY.md#chuẩn-bị-snapshot-và-e5)

```powershell
$env:PYTHONPATH = "api;pipeline"
$source = 'data/snapshots/local-core-v2'
$bundle = 'data/reports/rag/local-core-v2-bundle'
$snapshot = 'data/snapshots/local-rag-qa-v2'

.\.venv\Scripts\python.exe -B pipeline/scripts/verify_chunking.py --snapshot $source `
  --cache-dir models/hub --bundle-dir $bundle

.\.venv\Scripts\python.exe -m ai_library.rag_snapshot --source $source `
  --chunks "$bundle/chunks.jsonl" --bundle $bundle --output-dir $snapshot `
  --tokenizer-cache models/hub
```

Lệnh đầu chia đoạn và xuất `chunks.jsonl`, `mapping.jsonl`, `build-report.json` và FAISS theo từng ấn bản. Lệnh sau dùng lại chỉ mục sách, đối chiếu từng chunk với SQLite và ghi snapshot mới. Các bước build chạy với cache E5 tại máy. Snapshot tạo ra phục vụ demo localhost. Khi kích hoạt, dùng ID mới `local-rag-qa-v2`. [Cách kích hoạt và thử RAG](../README.md#3-kích-hoạt-snapshot-và-thử-rag)
