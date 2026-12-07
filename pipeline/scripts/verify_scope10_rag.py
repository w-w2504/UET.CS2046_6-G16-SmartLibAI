"""Bounded RAG retrieval and citation check against the accepted Reader text."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3

from ai_library.e5_encoder import E5Encoder
from src.services.catalog import open_catalog
from src.services.rag_retrieval import rank_chunks, select_chunks

def verify(snapshot: Path, report: Path, *, cache_dir: Path):
    SNAPSHOT, REPORT = Path(snapshot), Path(report)
    sid = SNAPSHOT.name
    with sqlite3.connect(SNAPSHOT/'catalog.sqlite') as db:
        db.row_factory = sqlite3.Row
        if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok' or db.execute('PRAGMA foreign_key_check').fetchall():
            raise ValueError('SQLite integrity or foreign keys failed')
        books = [dict(row) for row in db.execute('SELECT book_id,title FROM books WHERE has_fulltext=1 ORDER BY book_id')]
        if len(books) != 10:
            raise ValueError('Expected exactly ten fulltext books')
        first = []
        for book in books:
            row = db.execute('SELECT chapter_id,text FROM chapters WHERE book_id=? ORDER BY order_no LIMIT 1',
                             (book['book_id'],)).fetchone()
            first.append(row)
        valid = 0
        for chunk in db.execute('SELECT * FROM chunks'):
            chapter = db.execute('SELECT book_id,text FROM chapters WHERE chapter_id=?',
                                 (chunk['chapter_id'],)).fetchone()
            if chapter is None or chapter['book_id'] != chunk['book_id'] or chunk['book_id'] not in {x['book_id'] for x in books}:
                raise ValueError('Chunk from another work or chapter')
            excerpt = chapter['text'][chunk['char_start']:chunk['char_end']]
            if excerpt != chunk['text'] or hashlib.sha256(excerpt.encode()).hexdigest() != chunk['content_hash']:
                raise ValueError('Chunk citation offset or content hash mismatch')
            paragraphs = db.execute('SELECT order_no,char_start,char_end FROM paragraphs WHERE chapter_id=? '
                                    'AND order_no BETWEEN ? AND ? ORDER BY order_no',
                                    (chunk['chapter_id'],chunk['paragraph_start'],chunk['paragraph_end'])).fetchall()
            if (not paragraphs or paragraphs[0]['order_no'] != chunk['paragraph_start']
                    or paragraphs[-1]['order_no'] != chunk['paragraph_end']):
                raise ValueError('Chunk paragraph citation mismatch')
            valid += 1
    encoder = E5Encoder(cache_dir=cache_dir)
    questions = [row['text'][:110] for row in first]
    queries = encoder.encode_queries(questions)
    outcomes = []
    with open_catalog(SNAPSHOT, sid, allow_local_core=True) as catalog:
        for book, chapter, vector in zip(books, first, queries):
            hits = rank_chunks(catalog, SNAPSHOT, book['book_id'], vector[None, :],
                               chapter_id=chapter['chapter_id'])
            selected = select_chunks(hits)
            if not selected or any(hit.chunk['book_id'] != book['book_id']
                                   or hit.chunk['chapter_id'] != chapter['chapter_id'] for hit in selected):
                raise ValueError('Chapter-scoped retrieval leaked or returned no evidence')
            outcomes.append({'book_id':book['book_id'],'title':book['title'],
                             'chapter_id':chapter['chapter_id'],'retrieved':len(selected),
                             'top_score':round(selected[0].score, 5),
                             'chunk_id':selected[0].chunk['chunk_id']})
    report = {'snapshot_id':sid,'checked_at':datetime.now(timezone.utc).isoformat(timespec='seconds'),
              'books':outcomes,'validated_chunk_offsets':valid,'cross_book_leakage':False,
              'chapter_scope_leakage':False}
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps({'books':len(outcomes),'chunks':valid,'retrieval_pass':True,
                      'lowest_top_score':min(x['top_score'] for x in outcomes)}, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot', required=True, type=Path)
    parser.add_argument('--report', required=True, type=Path)
    parser.add_argument('--tokenizer-cache', default=Path('models/hub'), type=Path,
                        help='Local E5 model cache (default: models/hub)')
    args = parser.parse_args()
    verify(args.snapshot, args.report, cache_dir=args.tokenizer_cache)


if __name__ == '__main__':
    main()
