"""Import pinned Sợi tóc into a fresh local staging snapshot after user rights approval.

This script refuses to run without an explicit approval marker. It uses the cached
Wikisource revision and compares all prose blocks against the cached EPUB.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import uuid
import zipfile

from bs4 import BeautifulSoup
from ai_library.snapshot_validation import validate_snapshot_directory
from src.services.catalog import TABLES, dataset_hash
from fulltext_discovery.cli import Cache, WikisourceAdapter, txt_blocks

BOOK='B_a05863b4-54fc-48a5-883f-826f06cb96e2'
PAGE='Sợi tóc (truyện ngắn)'
REVISION=204927
TALK_REVISION=151603
EPUB_URL='https://van-hoc.pages.dev/epub/thach-lam-soi-toc.epub'
EPUB_SHA='2e45379d165da30316e559ac522a091ef695efaa3f73ca90c4896b942670f494'
NAMESPACE=uuid.UUID('8cd07250-fd22-49af-9f52-637383d49880')

def sha(path:Path)->str:return hashlib.sha256(path.read_bytes()).hexdigest()
def uid(prefix:str,key:str)->str:return f'{prefix}_{uuid.uuid5(NAMESPACE,key)}'

def load_pinned_source(cache_path:Path):
    cache=Cache(cache_path,0,10,0,offline=True)
    raw=cache.get(EPUB_URL,binary=True)
    if hashlib.sha256(raw).hexdigest()!=EPUB_SHA:raise ValueError('Pinned EPUB SHA mismatch')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        epub=txt_blocks(BeautifulSoup(z.read('EPUB/text/ch001.xhtml'),'html.parser').body)
    rev,body=cache.wiki(PAGE)
    talk_rev,_=cache.wiki('Thảo luận:'+PAGE)
    if rev!=REVISION or talk_rev!=TALK_REVISION:raise ValueError('Pinned Wikisource revision changed')
    prose=body.select_one('.prose')
    if prose is None:raise ValueError('Wikisource prose body missing')
    source=txt_blocks(BeautifulSoup(str(prose),'html.parser'))
    if epub[0]!='Sợi tóc' or len(epub)!=76 or len(source)!=76:raise ValueError('Unexpected source structure')
    # EPUB includes a title block; Wikisource contains a decorative separator.
    compared=[p for p in source if p!='*']
    if len(compared)!=75 or [p.replace('\n',' ') for p in epub[1:]]!=[p.replace('\n',' ') for p in compared]:
        raise ValueError('EPUB and pinned Wikisource prose differ')
    if any('SmartLibAI — Ghi công' in p for p in source):raise ValueError('Project notice in source')
    return source

def build(source:Path,output:Path,cache:Path,approval:str):
    if approval!='user-approved-local-staging':raise ValueError('Explicit local staging rights approval required')
    source=source.resolve();output=output.absolute()
    if output.exists():raise FileExistsError(output)
    paragraphs=load_pinned_source(cache)
    proof=validate_snapshot_directory(source);manifest=proof['manifest']
    if manifest['counts']['fulltext_work_count']!=4:raise ValueError('Expected four accepted books')
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.reader-soi-',dir=output.parent) as temp:
        stage=Path(temp)/output.name;stage.mkdir()
        for entry in manifest['files']:
            src=source/entry['path'];dst=stage/entry['path'];dst.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(src,dst)
            if sha(dst)!=entry['sha256']:raise ValueError('Copy mismatch')
        db=sqlite3.connect(stage/'catalog.sqlite')
        try:
            db.execute('PRAGMA foreign_keys=ON');db.execute('BEGIN');db.execute('PRAGMA defer_foreign_keys=ON')
            baseline={x[0]:(x[1],x[2]) for x in db.execute('SELECT book_id,title,summary FROM books')}
            if db.execute('SELECT has_fulltext FROM books WHERE book_id=?',(BOOK,)).fetchone()!=(0,):
                raise ValueError('Sợi tóc was already fulltext')
            sid=output.name;chapter=uid('H',f'{BOOK}|{REVISION}|{TALK_REVISION}')
            body='\n\n'.join(paragraphs)
            db.execute('INSERT INTO chapters VALUES (?,?,?,?,?,?,?)',(sid,chapter,BOOK,1,'Sợi tóc',body,hashlib.sha256(body.encode()).hexdigest()))
            offset=0
            for order,p in enumerate(paragraphs,1):
                pid=uid('P',f'{chapter}|{order}|{hashlib.sha256(p.encode()).hexdigest()}')
                db.execute('INSERT INTO paragraphs VALUES (?,?,?,?,?,?,?)',(sid,pid,chapter,order,p,offset,offset+len(p)))
                offset+=len(p)+2
            reviewed=datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')
            url='https://vi.wikisource.org/wiki/S%E1%BB%A3i_t%C3%B3c_(truy%E1%BB%87n_ng%E1%BA%AFn)?oldid=204927'
            note=('Thạch Lam, Sợi tóc (truyện ngắn), rút từ tập Sợi tóc, Nxb Đời nay, Hà Nội, 1942; '
                  'trang thảo luận Wikisource rev 151603 ghi văn kiện hoàn tất. '
                  '75 đoạn văn xuôi khớp EPUB dẫn xuất SHA-256 '+EPUB_SHA+' sau chuẩn hóa xuống dòng; '
                  'dấu * phân cảnh của trang nguồn được giữ riêng trong văn bản.')
            rights=('Chỉ được người dùng duyệt phục vụ trên staging localhost; tác phẩm gốc được Wikisource '
                    'đánh dấu phạm vi công cộng tại Việt Nam ở trang tác gia Thạch Lam; nội dung biên tập '
                    'Wikisource ghi CC BY-SA. Giữ ghi công tác giả, ấn bản, URL và đóng góp Wikisource riêng khỏi nguyên tác.')
            db.execute('INSERT INTO sources VALUES (?,?,?,?,?,?,?,?,?,?)',
                       (sid,uid('R',f'{BOOK}|{REVISION}|fulltext'),BOOK,'fulltext',url,note,'approved',rights,reviewed,'user-approved-local-staging'))
            db.execute('UPDATE books SET has_fulltext=1 WHERE book_id=?',(BOOK,))
            for table in TABLES:db.execute(f'UPDATE {table} SET snapshot_id=?',(sid,))
            if baseline!={x[0]:(x[1],x[2]) for x in db.execute('SELECT book_id,title,summary FROM books')}:
                raise ValueError('Book metadata or summary changed')
            if db.execute('PRAGMA foreign_key_check').fetchall():raise ValueError('Foreign keys invalid')
            mapping=[dict(zip(('snapshot_id','index_name','row_id','object_id','content_hash'),x)) for x in db.execute('SELECT * FROM vector_mapping ORDER BY index_name,row_id')]
            counts={'book_count':db.execute('SELECT count(*) FROM books').fetchone()[0],
                    'work_count':db.execute('SELECT count(*) FROM works').fetchone()[0],
                    'fulltext_work_count':db.execute('SELECT count(DISTINCT work_id) FROM books WHERE has_fulltext=1').fetchone()[0]}
            if counts['fulltext_work_count']!=5:raise ValueError('Expected five Reader works')
            db.commit()
        finally:db.close()
        (stage/'mapping.jsonl').write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in mapping),encoding='utf-8',newline='\n')
        files=[{'path':x['path'],'sha256':sha(stage/x['path']),'size_bytes':(stage/x['path']).stat().st_size} for x in manifest['files']]
        manifest.update(snapshot_id=output.name,created_at=reviewed,files=files,dataset_hash=dataset_hash(files))
        manifest['counts'].update(counts)
        (stage/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        validate_snapshot_directory(stage);stage.rename(output)
    if sha(source/'books.faiss')!=sha(output/'books.faiss'):raise ValueError('Book FAISS changed')
    return {'snapshot':str(output),'counts':counts,'chapter_id':chapter,'paragraphs':len(paragraphs)}

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--source',type=Path,required=True);ap.add_argument('--output',type=Path,required=True)
    ap.add_argument('--cache',type=Path,required=True);ap.add_argument('--approval',required=True)
    a=ap.parse_args();print(json.dumps(build(a.source,a.output,a.cache,a.approval),ensure_ascii=False))
