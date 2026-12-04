"""Checkpointed local E5 RAG build for the ten accepted Reader works.

Only exact chunk-row matches with the validated old RAG snapshot may reuse a
FAISS index. Otherwise this uses the repository's tokenizer, encoder, chunker,
and official rag_snapshot assembler. No paid embedding service is involved.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
from time import monotonic

import faiss

from ai_library.e5_encoder import DIMENSION, E5Encoder, MODEL_ID, REVISION
from ai_library.rag_snapshot import build_rag_snapshot
from ai_library.snapshot_validation import validate_snapshot_directory
from ai_library.text_utils import TextTokenizerHelper, chunk_chapter

def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_jsonl(path: Path, rows):
    tmp = path.with_suffix(path.suffix+'.tmp')
    with tmp.open('w', encoding='utf-8', newline='\n') as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False)+'\n')
    tmp.replace(path)


def old_rows(db: sqlite3.Connection, book_id: str):
    rows = db.execute('SELECT c.* FROM vector_mapping m JOIN chunks c '
                      'ON c.snapshot_id=m.snapshot_id AND c.chunk_id=m.object_id '
                      'WHERE m.index_name=? ORDER BY m.row_id', ('chunks:'+book_id,)).fetchall()
    result = []
    for row in rows:
        value = dict(row)
        value.pop('snapshot_id')
        result.append(value)
    return result


def checkpoint_valid(meta_path: Path, chunk_path: Path, index_path: Path, source_sha: str):
    if not meta_path.exists():
        return False
    meta = json.loads(meta_path.read_text(encoding='utf-8'))
    if (meta.get('source_manifest_sha256') != source_sha or meta.get('model_id') != MODEL_ID
            or meta.get('revision') != REVISION or meta.get('dimension') != DIMENSION
            or not chunk_path.exists() or not index_path.exists()
            or meta.get('chunks_sha256') != sha(chunk_path)
            or meta.get('index_sha256') != sha(index_path)):
        raise ValueError('Existing checkpoint is stale or corrupt: '+str(meta_path))
    rows = [json.loads(line) for line in chunk_path.read_text(encoding='utf-8').splitlines()]
    index = faiss.read_index(str(index_path))
    if len(rows) != meta['chunk_count'] or index.ntotal != len(rows) or index.d != DIMENSION:
        raise ValueError('Checkpoint vector count or dimension mismatch: '+str(meta_path))
    return True


def build(source: Path, old: Path | None, root: Path, output: Path, cache: Path):
    source, root, output, cache = map(Path, (source, root, output, cache))
    old = Path(old) if old is not None else None
    SOURCE, OLD, ROOT, OUTPUT, CACHE = source, old, root, output, cache
    started = monotonic()
    os.environ.setdefault('HF_HUB_OFFLINE', '1')
    os.environ.setdefault('TRANSFORMERS_OFFLINE', '1')
    os.environ.setdefault('OMP_NUM_THREADS', '2')
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT)
    source_proof = validate_snapshot_directory(SOURCE)
    old_proof = validate_snapshot_directory(OLD) if OLD else None
    source_manifest = source_proof['manifest']
    old_manifest = old_proof['manifest'] if old_proof else None
    if old_manifest and (source_manifest['embedding'] != old_manifest['embedding']
            or sha(SOURCE/'books.faiss') != sha(OLD/'books.faiss')):
        raise ValueError('Book vector configuration or FAISS hash differs')
    if source_manifest['counts']['fulltext_work_count'] != 10:
        raise ValueError('Expected ten accepted Reader works')
    ROOT.mkdir(parents=True, exist_ok=True)
    (ROOT/'books').mkdir(exist_ok=True)
    (ROOT/'indexes/chunks').mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(f'file:{SOURCE.resolve()/"catalog.sqlite"}?mode=ro', uri=True) as db:
        db.row_factory = sqlite3.Row
        books = [row['book_id'] for row in db.execute('SELECT book_id FROM books WHERE has_fulltext=1 ORDER BY book_id')]
        chapters = db.execute('SELECT book_id,chapter_id,text FROM chapters ORDER BY book_id,order_no').fetchall()
        paragraphs = defaultdict(list)
        for row in db.execute('SELECT * FROM paragraphs ORDER BY chapter_id,order_no'):
            paragraphs[row['chapter_id']].append(dict(row))
    chapters_by_book = defaultdict(list)
    for row in chapters:
        chapters_by_book[row['book_id']].append(row)
    tokenizer = TextTokenizerHelper.from_pretrained(cache_dir=CACHE)
    encoder = None
    reused = rebuilt = 0
    with sqlite3.connect(f'file:{OLD.resolve()/"catalog.sqlite"}?mode=ro', uri=True) if OLD else sqlite3.connect(':memory:') as old_db:
        old_db.row_factory = sqlite3.Row
        for number, book_id in enumerate(books, 1):
            chunk_path = ROOT/'books'/f'{book_id}.jsonl'
            index_path = ROOT/'indexes/chunks'/f'{book_id}.faiss'
            meta_path = ROOT/'books'/f'{book_id}.checkpoint.json'
            if checkpoint_valid(meta_path, chunk_path, index_path, source_proof['manifest_sha256']):
                meta = json.loads(meta_path.read_text(encoding='utf-8'))
                reused += meta['mode'] == 'reused_exact'
                rebuilt += meta['mode'] == 'encoded_local_e5'
                print(f'{number}/{len(books)} {book_id}: checkpoint {meta["chunk_count"]} chunks', flush=True)
                continue
            chunks = []
            for chapter in chapters_by_book[book_id]:
                chunks.extend(chunk_chapter(book_id, chapter['chapter_id'], chapter['text'],
                                            paragraphs[chapter['chapter_id']], tokenizer))
            prior = old_rows(old_db, book_id) if OLD else []
            old_index = OLD/'chunks'/f'{book_id}.faiss' if OLD else None
            if old_index and prior == chunks and old_index.exists():
                prior_index = faiss.read_index(str(old_index))
                if prior_index.d != DIMENSION or prior_index.ntotal != len(chunks):
                    raise ValueError('Old index shape mismatch for '+book_id)
                shutil.copy2(old_index, index_path)
                mode = 'reused_exact'
                reused += 1
            else:
                if encoder is None:
                    encoder = E5Encoder(cache_dir=CACHE)
                vectors = encoder.encode_passages([row['text'] for row in chunks])
                index = faiss.IndexFlatIP(DIMENSION)
                index.add(vectors)
                tmp = index_path.with_suffix('.faiss.tmp')
                faiss.write_index(index, str(tmp))
                tmp.replace(index_path)
                mode = 'encoded_local_e5'
                rebuilt += 1
            write_jsonl(chunk_path, chunks)
            meta = {'book_id':book_id,'source_manifest_sha256':source_proof['manifest_sha256'],
                    'model_id':MODEL_ID,'revision':REVISION,'dimension':DIMENSION,
                    'mode':mode,'chunk_count':len(chunks),'chunks_sha256':sha(chunk_path),
                    'index_sha256':sha(index_path)}
            meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
            print(f'{number}/{len(books)} {book_id}: {mode}, {len(chunks)} chunks, '
                  f'{monotonic()-started:.1f}s', flush=True)
    all_chunks = []
    mapping = []
    for book_id in books:
        rows = [json.loads(line) for line in (ROOT/'books'/f'{book_id}.jsonl').read_text(encoding='utf-8').splitlines()]
        index = faiss.read_index(str(ROOT/'indexes/chunks'/f'{book_id}.faiss'))
        if index.ntotal != len(rows) or index.d != DIMENSION:
            raise ValueError('Final index mismatch for '+book_id)
        all_chunks.extend(rows)
        mapping.extend({'snapshot_id':SOURCE.name,'index_name':'chunks:'+book_id,'row_id':number,
                        'object_id':row['chunk_id'],'content_hash':row['content_hash']}
                       for number,row in enumerate(rows))
    chunk_file = ROOT/'chunks.jsonl'
    bundle = ROOT/'indexes'
    write_jsonl(chunk_file, all_chunks)
    write_jsonl(bundle/'mapping.jsonl', mapping)
    report = {'chunk_file_sha256':sha(chunk_file),'source_manifest_sha256':source_proof['manifest_sha256'],
              'model_id':MODEL_ID,'revision':REVISION,'dimension':DIMENSION,
              'book_count':len(books),'chapter_count':len(chapters),'vector_count':len(all_chunks),
              'reused_exact_books':reused,'encoded_local_e5_books':rebuilt,'encoder_batch_size':8,
              'elapsed_seconds':round(monotonic()-started,1)}
    (bundle/'build-report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print('Assembling official RAG snapshot...', flush=True)
    result = build_rag_snapshot(SOURCE, chunk_file, bundle, OUTPUT, tokenizer=tokenizer)
    print(json.dumps({'build_report':report,'snapshot':result}, ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True, help='Validated ten-work Reader core')
    parser.add_argument('--old-rag', type=Path, help='Optional validated exact-vector reuse source')
    parser.add_argument('--report-root', type=Path, required=True, help='Checkpoint and bundle output directory')
    parser.add_argument('--output', type=Path, required=True, help='New RAG snapshot directory')
    parser.add_argument('--tokenizer-cache', type=Path, required=True, help='Local E5 revision cache')
    args = parser.parse_args()
    build(args.source, args.old_rag, args.report_root, args.output, args.tokenizer_cache)


if __name__ == '__main__':
    main()
