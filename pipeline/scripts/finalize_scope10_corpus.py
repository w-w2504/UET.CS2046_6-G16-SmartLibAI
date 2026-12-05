"""Freeze the user-accepted Reader v4 text in a separate validated core snapshot."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory

from ai_library.snapshot_validation import validate_snapshot_directory
from src.services.catalog import TABLES, dataset_hash

WORKS = ('Sống chết mặc bay', 'Cha con nghĩa nặng', 'Con nhà nghèo',
         'Nửa chừng xuân', 'Sợi tóc', 'Anh phải sống', 'Sống mòn',
         'Hai Thà cưới vợ', 'Thầy Chung trúng số', 'Dây oan')


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def finalize(source: Path, output: Path, report: Path):
    SOURCE, OUTPUT, REPORT = map(Path, (source, output, report))
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT)
    proof = validate_snapshot_directory(SOURCE)
    manifest = proof['manifest']
    if manifest['counts']['fulltext_work_count'] != 10 or manifest['counts']['vector_count'] != {'books': 306}:
        raise ValueError('Expected Reader v4 with ten works and 306 book vectors')
    with sqlite3.connect(SOURCE/'catalog.sqlite') as db:
        rows = db.execute('SELECT book_id,title FROM books WHERE has_fulltext=1').fetchall()
        if {title for _, title in rows} != set(WORKS):
            raise ValueError('Reader corpus does not match ten user-accepted titles')
        chapter_proof = db.execute('SELECT chapter_id,text_hash FROM chapters ORDER BY chapter_id').fetchall()
        paragraph_proof = db.execute('SELECT paragraph_id,text FROM paragraphs ORDER BY paragraph_id').fetchall()
        book_proof = db.execute('SELECT book_id,title,summary FROM books ORDER BY book_id').fetchall()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.scope10-accepted-', dir=OUTPUT.parent) as temporary:
        stage = Path(temporary)/OUTPUT.name
        stage.mkdir()
        for entry in manifest['files']:
            src = SOURCE/entry['path']
            dst = stage/entry['path']
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            if sha(dst) != entry['sha256']:
                raise ValueError('Source file hash changed during copy')
        db = sqlite3.connect(stage/'catalog.sqlite')
        try:
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('BEGIN')
            db.execute('PRAGMA defer_foreign_keys=ON')
            note = (' Reader UX: USER_ACCEPTED 10/10 by direct user review on 2026-12-04, '
                    'snapshot local-reader-scope10-v4. This is reading-experience acceptance, '
                    'not a claim of absolute scholarly collation or new rights approval.')
            for bid, _ in rows:
                count = db.execute("UPDATE sources SET source_note=source_note || ? "
                                   "WHERE book_id=? AND content_type='fulltext' AND rights_status='approved'",
                                   (note, bid)).rowcount
                if count != 1:
                    raise ValueError(f'Expected one approved fulltext source for {bid}, got {count}')
            for table in TABLES:
                db.execute(f'UPDATE {table} SET snapshot_id=?', (OUTPUT.name,))
            if chapter_proof != db.execute('SELECT chapter_id,text_hash FROM chapters ORDER BY chapter_id').fetchall():
                raise ValueError('Chapter content changed')
            if paragraph_proof != db.execute('SELECT paragraph_id,text FROM paragraphs ORDER BY paragraph_id').fetchall():
                raise ValueError('Paragraph content changed')
            if book_proof != db.execute('SELECT book_id,title,summary FROM books ORDER BY book_id').fetchall():
                raise ValueError('Book metadata or summary changed')
            if db.execute('PRAGMA foreign_key_check').fetchall():
                raise ValueError('Foreign key failure')
            mapping = [dict(zip(('snapshot_id','index_name','row_id','object_id','content_hash'), row))
                       for row in db.execute('SELECT * FROM vector_mapping ORDER BY index_name,row_id')]
            db.commit()
        finally:
            db.close()
        (stage/'mapping.jsonl').write_text(''.join(json.dumps(x, ensure_ascii=False)+'\n' for x in mapping),
                                           encoding='utf-8', newline='\n')
        files = [{'path': x['path'], 'sha256': sha(stage/x['path']),
                  'size_bytes': (stage/x['path']).stat().st_size} for x in manifest['files']]
        manifest.update(snapshot_id=OUTPUT.name,
                        created_at=datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z'),
                        files=files, dataset_hash=dataset_hash(files))
        (stage/'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
        validate_snapshot_directory(stage)
        stage.rename(OUTPUT)
    if sha(SOURCE/'books.faiss') != sha(OUTPUT/'books.faiss'):
        raise ValueError('Book FAISS changed')
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps({'source_snapshot':SOURCE.name,'accepted_snapshot':OUTPUT.name,
                                  'acceptance':'USER_ACCEPTED_READER_EXPERIENCE',
                                  'accepted_titles':list(WORKS),'chapter_text_unchanged':True,
                                  'paragraph_text_unchanged':True,'book_faiss_sha256':sha(OUTPUT/'books.faiss'),
                                  'source_manifest_sha256':proof['manifest_sha256'],
                                  'scholarly_fidelity_claim':False}, ensure_ascii=False, indent=2)+'\n',
                      encoding='utf-8')
    print(json.dumps({'snapshot':str(OUTPUT),'accepted_works':len(WORKS),
                      'book_faiss_sha256':sha(OUTPUT/'books.faiss')}, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    finalize(args.source, args.output, args.report)


if __name__ == '__main__':
    main()
