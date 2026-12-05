"""Bounded RC regression: byte preservation, catalog scope, Reader and core API."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sqlite3

import requests

from ai_library.snapshot_validation import validate_snapshot_directory


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(rc: Path, previous: Path, base_url: str) -> dict:
    proof = validate_snapshot_directory(rc)
    manifest = proof['manifest']
    assert manifest['capabilities']['rag'] is True
    assert manifest['counts']['book_count'] == 306
    assert manifest['counts']['fulltext_work_count'] == 10
    assert manifest['counts']['vector_count']['books'] == 306
    assert len(manifest['counts']['vector_count']) == 11
    assert sum(n for key, n in manifest['counts']['vector_count'].items() if key != 'books') == 1385
    assert sha(rc/'books.faiss') == sha(previous/'books.faiss') == '4b81b880b957ed8216c00356d002ed9fd484685733820def5af8d740d6ae0870'
    assert sha(rc/'rag_vi_v1.txt') == sha(previous/'rag_vi_v1.txt')
    assert {p.name: sha(p) for p in (rc/'chunks').glob('*.faiss')} == {
        p.name: sha(p) for p in (previous/'chunks').glob('*.faiss')}
    with sqlite3.connect(rc/'catalog.sqlite') as db, sqlite3.connect(previous/'catalog.sqlite') as old:
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
        assert db.execute('SELECT COUNT(*) FROM books WHERE has_fulltext=0').fetchone()[0] == 296
        assert db.execute('SELECT COUNT(DISTINCT work_id) FROM books WHERE has_fulltext=1').fetchone()[0] == 10
        assert db.execute('SELECT COUNT(DISTINCT book_id) FROM chunks').fetchone()[0] == 10
        assert db.execute('SELECT COUNT(*) FROM chapters').fetchone()[0] == 94
        for table, columns in (
            ('books', 'book_id,title,summary,has_fulltext,work_id'),
            ('chapters', 'chapter_id,book_id,order_no,title,text,text_hash'),
            ('paragraphs', 'paragraph_id,chapter_id,order_no,text,char_start,char_end'),
            ('chunks', 'chunk_id,book_id,chapter_id,paragraph_start,paragraph_end,char_start,char_end,text,token_count,content_hash'),
        ):
            assert db.execute(f'SELECT {columns} FROM {table} ORDER BY 1').fetchall() == old.execute(
                f'SELECT {columns} FROM {table} ORDER BY 1').fetchall(), table
        works = db.execute('SELECT book_id FROM books WHERE has_fulltext=1 ORDER BY book_id').fetchall()
        chapters = {bid: db.execute('SELECT chapter_id,title,text FROM chapters WHERE book_id=? ORDER BY order_no',
                                     (bid,)).fetchall() for (bid,) in works}
    base = base_url.rstrip('/')
    session = requests.Session()
    health = session.get(base+'/health', timeout=15).json()
    assert health['snapshot_id'] == rc.name and all(health[k] for k in
        ('catalog_ready', 'search_ready', 'recommend_ready', 'rag_ready'))
    sampled = 0
    for (bid,) in works:
        detail = session.get(f'{base}/books/{bid}', params={'snapshot_id':rc.name}, timeout=15)
        detail.raise_for_status()
        assert detail.json()['book']['rag_available'] is True
        toc = session.get(f'{base}/books/{bid}/chapters', params={'snapshot_id':rc.name}, timeout=15)
        toc.raise_for_status()
        expected = chapters[bid]
        assert [(r['chapter_id'], r['title']) for r in toc.json()['items']] == [
            (cid, title) for cid, title, _ in expected]
        for pos in {0, len(expected)//2, len(expected)-1}:
            cid, title, content = expected[pos]
            response = session.get(f'{base}/chapters/{cid}', params={'snapshot_id':rc.name}, timeout=15)
            response.raise_for_status()
            actual = response.json()['chapter']
            assert actual['title'] == title and actual['text'] == content
            sampled += 1
    for bid in ('B_07ec13f8-396a-4f20-a33e-d1dfcd3cd7a8',):
        book = session.get(f'{base}/books/{bid}', params={'snapshot_id':rc.name}, timeout=15).json()['book']
        assert book['rag_available']
    search = session.post(base+'/search', json={'q':'truyện gia đình','k':3,'snapshot_id':rc.name}, timeout=35)
    rec = session.post(base+'/recommend', json={'seed_book_ids':['SLB_B0001'],'k':3,'snapshot_id':rc.name}, timeout=35)
    search.raise_for_status(); rec.raise_for_status()
    assert search.json()['items'] and rec.json()['items']
    scope = session.post(base+'/qa', json={'book_id':'B_acdaa0b8-2348-4cbb-b68c-0f75aa2bc51b',
                                           'snapshot_id':rc.name,'question':'Tóm tắt toàn bộ sách'}, timeout=15)
    scope.raise_for_status()
    assert scope.json()['status'] == 'out_of_scope' and not scope.json()['citations']
    return {'snapshot_id':rc.name,'manifest_sha256':proof['manifest_sha256'],
            'book_faiss_sha256':sha(rc/'books.faiss'),'chapter_samples':sampled,
            'index_bytes_identical_to_previous':True,'book_metadata_and_text_identical_to_previous':True,
            'catalog_books':306,'reader_works':10,'metadata_only_books':296,'rag_works':10,
            'rag_vectors':1385,'health':{k:health[k] for k in
            ('catalog_ready','search_ready','recommend_ready','rag_ready','snapshot_id')},
            'search_results':len(search.json()['items']),'recommendation_results':len(rec.json()['items']),
            'out_of_scope':scope.json()['status']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot', required=True, type=Path)
    parser.add_argument('--previous', required=True, type=Path)
    parser.add_argument('--api', default='http://127.0.0.1:8013/api/v1')
    parser.add_argument('--report', required=True, type=Path)
    args = parser.parse_args()
    result = check(args.snapshot, args.previous, args.api)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
