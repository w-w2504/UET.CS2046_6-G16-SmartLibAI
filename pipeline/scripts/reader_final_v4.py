"""Create a separate Reader v4 snapshot with auditable, narrow text changes."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile

from ai_library.snapshot_validation import validate_snapshot_directory
from src.services.catalog import TABLES, dataset_hash
from reader_hyphen_audit import BOOKS

HAI = BOOKS['Hai Thà cưới vợ']
DAY = BOOKS['Dây oan']
CHUNG = BOOKS['Thầy Chung trúng số']

# Reviewed title-case common nouns only. Names and uncertain forms stay verbatim.
SAFE_PAIRS = {
    HAI: {'Ðàn-bà', 'Ðàn-ông'},
    DAY: {'Vui-vẻ', 'Tội-ác', 'Ðịa-ngục', 'Ðạo-đức', 'Khốn-khổ',
          'Thông-ngôn', 'Giáo-sư', 'Giáo-viên', 'Tử-tế', 'Ái-tình',
          'Hôn-nhơn', 'Nhơn-duyên', 'Quả-báo', 'Tử-thi', 'Gốc-gác',
          'Hành-khách', 'Tu-niệm', 'Tam-chướng', 'Khách-trú',
          'Khác-trú', 'Tòa-Án', 'Nhà-Nước', 'Hương-chức', 'Hương-Chức'},
}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def text_hash(value: str) -> str:
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def transform(text: str, book_id: str, chapter_id: str, paragraph_id: str):
    changes = []
    for pair in sorted(SAFE_PAIRS.get(book_id, ())):
        pattern = re.compile(r'(?<!\w)' + re.escape(pair) + r'(?!\w)')
        def substitute(match):
            after = pair.replace('-', ' ')
            changes.append({'book_id': book_id, 'chapter_id': chapter_id,
                            'paragraph_id': paragraph_id, 'rule': 'reviewed_common_noun',
                            'before': pair, 'after': after,
                            'offset_in_input_paragraph': match.start(),
                            'context_before': text[max(0, match.start()-35):match.end()+35]})
            return after
        text = pattern.sub(substitute, text)
    if book_id == CHUNG:
        # Wikisource's superscript reference was flattened to [n] by txt_blocks.
        # Keep the reference number and insert a word boundary for Reader display.
        pattern = re.compile(r'(?<=[^\s\[])(\[\d+\])')
        def separate(match):
            changes.append({'book_id': book_id, 'chapter_id': chapter_id,
                            'paragraph_id': paragraph_id, 'rule': 'editorial_footnote_spacing',
                            'before': match.group(1), 'after': ' ' + match.group(1),
                            'offset_in_input_paragraph': match.start(),
                            'context_before': text[max(0, match.start()-35):match.end()+35]})
            return ' ' + match.group(1)
        text = pattern.sub(separate, text)
    return text, changes


def build(source: Path, output: Path, log: Path, dry_run: bool):
    source = source.resolve()
    output = output.absolute()
    if output.exists() and not dry_run:
        raise FileExistsError(output)
    source_validation = validate_snapshot_directory(source)
    manifest = source_validation['manifest']
    if manifest['counts']['fulltext_work_count'] != 10 or manifest['counts']['vector_count'] != {'books': 306}:
        raise ValueError('Expected ten-book Reader v3')
    changes = []
    updated = {}
    with sqlite3.connect(source/'catalog.sqlite') as db:
        for book_id in (HAI, DAY, CHUNG):
            rows = db.execute('SELECT p.paragraph_id,p.chapter_id,p.text FROM paragraphs p '
                              'JOIN chapters c ON c.chapter_id=p.chapter_id WHERE c.book_id=? '
                              'ORDER BY c.order_no,p.order_no', (book_id,)).fetchall()
            for pid, cid, original in rows:
                result, edits = transform(original, book_id, cid, pid)
                if result != original:
                    if book_id in (HAI, DAY):
                        assert len(result) == len(original)
                        assert all(a == b or a == '-' and b == ' ' for a, b in zip(original, result))
                    else:
                        assert result.replace(' [', '[') == original
                    updated[pid] = result
                changes.extend(edits)
    counts = Counter(x['book_id'] for x in changes)
    if dry_run:
        return {'dry_run': True, 'changes': dict(counts), 'paragraphs': len(updated)}
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.reader-v4-', dir=output.parent) as temp:
        stage = Path(temp)/output.name
        stage.mkdir()
        for entry in manifest['files']:
            src = source/entry['path']
            dst = stage/entry['path']
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            if digest(dst) != entry['sha256']:
                raise ValueError('Copy hash mismatch')
        db = sqlite3.connect(stage/'catalog.sqlite')
        try:
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('BEGIN')
            db.execute('PRAGMA defer_foreign_keys=ON')
            accepted = [x[0] for x in db.execute('SELECT book_id FROM books WHERE has_fulltext=1')
                        if x[0] not in (HAI, DAY, CHUNG)]
            if len(accepted) != 7:
                raise ValueError('Expected seven previously accepted works')
            fingerprints = {bid: db.execute('SELECT chapter_id,text_hash FROM chapters WHERE book_id=? '
                                            'ORDER BY order_no', (bid,)).fetchall() for bid in accepted}
            book_metadata = db.execute('SELECT book_id,title,summary FROM books ORDER BY book_id').fetchall()
            for pid, value in updated.items():
                db.execute('UPDATE paragraphs SET text=? WHERE paragraph_id=?', (value, pid))
            for book_id in (HAI, DAY, CHUNG):
                chapter_ids = [x[0] for x in db.execute('SELECT chapter_id FROM chapters WHERE book_id=? '
                                                       'ORDER BY order_no', (book_id,))]
                for cid in chapter_ids:
                    paragraphs = db.execute('SELECT paragraph_id,text FROM paragraphs WHERE chapter_id=? '
                                            'ORDER BY order_no', (cid,)).fetchall()
                    offset = 0
                    for pid, value in paragraphs:
                        db.execute('UPDATE paragraphs SET char_start=?,char_end=? WHERE paragraph_id=?',
                                   (offset, offset+len(value), pid))
                        offset += len(value)+2
                    body = '\n\n'.join(value for _, value in paragraphs)
                    db.execute('UPDATE chapters SET text=?,text_hash=? WHERE chapter_id=?',
                               (body, text_hash(body), cid))
                note = (' Reader v4: nhãn mục đọc dùng tiêu đề nguồn; '
                        'các phép chuẩn hóa văn bản có log riêng. ')
                if book_id == CHUNG:
                    note += ('Dấu [n] là tham chiếu chú thích biên tập của Wikisource; '
                             'nội dung chú thích tra tại trang nguồn theo chương. '
                             'Từ ngữ chưa đối chiếu chắc chắn được giữ nguyên; QUALITY_REVIEW_PENDING.')
                else:
                    note += 'Tên riêng và dấu hội thoại giữ nguyên; QUALITY_REVIEW_PENDING.'
                db.execute("UPDATE sources SET source_note=source_note || ? WHERE book_id=? AND content_type='fulltext'",
                           (note, book_id))
            for table in TABLES:
                db.execute(f'UPDATE {table} SET snapshot_id=?', (output.name,))
            if book_metadata != db.execute('SELECT book_id,title,summary FROM books ORDER BY book_id').fetchall():
                raise ValueError('Book metadata changed')
            for bid, rows in fingerprints.items():
                if rows != db.execute('SELECT chapter_id,text_hash FROM chapters WHERE book_id=? '
                                      'ORDER BY order_no', (bid,)).fetchall():
                    raise ValueError('Accepted chapter changed')
            if db.execute('PRAGMA foreign_key_check').fetchall():
                raise ValueError('Foreign key failure')
            mapping = [dict(zip(('snapshot_id','index_name','row_id','object_id','content_hash'), row))
                       for row in db.execute('SELECT * FROM vector_mapping ORDER BY index_name,row_id')]
            db.commit()
        finally:
            db.close()
        (stage/'mapping.jsonl').write_text(''.join(json.dumps(row, ensure_ascii=False)+'\n' for row in mapping),
                                           encoding='utf-8', newline='\n')
        files = [{'path': row['path'], 'sha256': digest(stage/row['path']),
                  'size_bytes': (stage/row['path']).stat().st_size} for row in manifest['files']]
        manifest.update(snapshot_id=output.name,
                        created_at=datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z'),
                        files=files, dataset_hash=dataset_hash(files))
        (stage/'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
        validate_snapshot_directory(stage)
        stage.rename(output)
    if digest(source/'books.faiss') != digest(output/'books.faiss'):
        raise ValueError('Book index changed')
    report = {'source_snapshot': source.name, 'snapshot_id': output.name,
              'changes_by_book_id': dict(counts), 'changes': changes,
              'accepted_seven_content_unchanged': True,
              'book_index_sha256': digest(output/'books.faiss')}
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    return {'snapshot': str(output), 'changes': dict(counts), 'log': str(log)}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--log', required=True, type=Path)
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    print(json.dumps(build(args.source, args.output, args.log, args.dry_run), ensure_ascii=False))
