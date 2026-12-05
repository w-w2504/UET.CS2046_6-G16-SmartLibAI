"""Create a separate Reader scope snapshot from a validated staging snapshot.

Only already-present, accepted fulltexts can be retained. This command never imports
new text, changes book metadata, or touches book vectors and FAISS.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile

from ai_library.snapshot_validation import validate_snapshot_directory
from src.services.catalog import TABLES, dataset_hash

ACCEPTED_FOUR = (
    'B_acdaa0b8-2348-4cbb-b68c-0f75aa2bc51b',  # Song chet mac bay
    'SLB_B0001',                                   # Cha con nghia nang
    'B_cdd4a3dc-ce1b-4840-b9ee-3344862da924',  # Con nha ngheo
    'B_a00f6ca8-6bad-4214-b8fd-20871232352b',  # Nua chung xuan
)

def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()

def build(source: Path, output: Path, accepted: tuple[str,...]) -> dict:
    source=source.resolve();output=output.absolute()
    if output.exists():raise FileExistsError(output)
    if len(accepted)!=len(set(accepted)) or not set(ACCEPTED_FOUR).issubset(accepted):
        raise ValueError('The four user-accepted works must all be retained once')
    proof=validate_snapshot_directory(source);manifest=proof['manifest']
    if manifest['counts']['book_count']!=306 or manifest['counts']['vector_count']!={'books':306}:
        raise ValueError('Unexpected source catalog or book vectors')
    with sqlite3.connect(source/'catalog.sqlite') as db:
        present={row[0] for row in db.execute('SELECT book_id FROM books WHERE has_fulltext=1')}
        if not set(accepted).issubset(present):
            raise ValueError('Accepted work not present in source snapshot; import must be separately verified')
        baseline={row[0]:(row[1],row[2]) for row in db.execute('SELECT book_id,title,summary FROM books')}
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.reader-scope-',dir=output.parent) as tmp:
        stage=Path(tmp)/output.name;stage.mkdir()
        for entry in manifest['files']:
            src=source/entry['path'];dst=stage/entry['path'];dst.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(src,dst)
            if sha(dst)!=entry['sha256']:raise ValueError(f'Copy mismatch: {src}')
        db=sqlite3.connect(stage/'catalog.sqlite')
        try:
            db.execute('PRAGMA foreign_keys=ON');db.execute('BEGIN');db.execute('PRAGMA defer_foreign_keys=ON')
            placeholders=','.join('?' for _ in accepted)
            db.execute(f'DELETE FROM paragraphs WHERE chapter_id IN (SELECT chapter_id FROM chapters WHERE book_id NOT IN ({placeholders}))',accepted)
            db.execute(f'DELETE FROM chapters WHERE book_id NOT IN ({placeholders})',accepted)
            db.execute(f'UPDATE books SET has_fulltext=0 WHERE book_id NOT IN ({placeholders})',accepted)
            db.execute(f"UPDATE sources SET content_type='metadata', source_note='Reader scope staging: fulltext retained for provenance only. ' || source_note WHERE book_id NOT IN ({placeholders}) AND content_type='fulltext'",accepted)
            for table in TABLES:db.execute(f'UPDATE {table} SET snapshot_id=?',(output.name,))
            if db.execute('PRAGMA foreign_key_check').fetchall():raise ValueError('Foreign key failure')
            if baseline!={row[0]:(row[1],row[2]) for row in db.execute('SELECT book_id,title,summary FROM books')}:
                raise ValueError('Book metadata or summaries changed')
            mapping=[dict(zip(('snapshot_id','index_name','row_id','object_id','content_hash'),row)) for row in db.execute('SELECT * FROM vector_mapping ORDER BY index_name,row_id')]
            counts={'book_count':db.execute('SELECT count(*) FROM books').fetchone()[0],
                    'work_count':db.execute('SELECT count(*) FROM works').fetchone()[0],
                    'fulltext_work_count':db.execute('SELECT count(DISTINCT work_id) FROM books WHERE has_fulltext=1').fetchone()[0]}
            if counts['fulltext_work_count']!=len(accepted):raise ValueError('Fulltext count mismatch')
            db.commit()
        finally:db.close()
        (stage/'mapping.jsonl').write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in mapping),encoding='utf-8',newline='\n')
        files=[{'path':x['path'],'sha256':sha(stage/x['path']),'size_bytes':(stage/x['path']).stat().st_size} for x in manifest['files']]
        manifest.update(snapshot_id=output.name,created_at=datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z'),files=files,dataset_hash=dataset_hash(files))
        manifest['counts'].update(counts)
        (stage/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        validate_snapshot_directory(stage);stage.rename(output)
    if sha(source/'books.faiss')!=sha(output/'books.faiss'):raise ValueError('Book FAISS changed')
    return {'snapshot':str(output),'accepted':list(accepted),'counts':counts,'books_faiss_sha256':sha(output/'books.faiss')}

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--source',type=Path,required=True);ap.add_argument('--output',type=Path,required=True)
    ap.add_argument('--accepted',nargs='+',default=ACCEPTED_FOUR)
    args=ap.parse_args();print(json.dumps(build(args.source,args.output,tuple(args.accepted)),ensure_ascii=False))
