"""Bounded live API smoke check for a ten-work Reader staging snapshot."""
from __future__ import annotations
import argparse
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import requests

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--snapshot',type=Path,required=True);ap.add_argument('--base-url',required=True)
    ap.add_argument('--output',type=Path,required=True)
    a=ap.parse_args();sid=a.snapshot.name;base=a.base_url.rstrip('/')+'/api/v1'
    s=requests.Session();db=sqlite3.connect(a.snapshot/'catalog.sqlite');db.row_factory=sqlite3.Row
    try:
        if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('SQLite integrity')
        if db.execute('PRAGMA foreign_key_check').fetchall():raise ValueError('Foreign keys')
        works=[dict(row) for row in db.execute('SELECT book_id,title FROM books WHERE has_fulltext=1 ORDER BY book_id')]
        if len(works)!=10:raise ValueError('Expected exactly ten Reader books')
        health=s.get(base+'/health',timeout=10).json()
        if health['snapshot_id']!=sid or not all(health[x] for x in ('catalog_ready','search_ready','recommend_ready')) or health['rag_ready']:
            raise ValueError('Preview health mismatch')
        checks=[]
        for book in works:
            bid=book['book_id'];expected=[dict(x) for x in db.execute('SELECT chapter_id,title,text,text_hash FROM chapters WHERE book_id=? ORDER BY order_no',(bid,))]
            toc=s.get(f'{base}/books/{bid}/chapters',params={'snapshot_id':sid},timeout=12)
            toc.raise_for_status();items=toc.json()['items']
            if [x['chapter_id'] for x in items]!=[x['chapter_id'] for x in expected]:
                raise ValueError(bid+' TOC mismatch')
            sample=sorted({0,len(expected)//2,len(expected)-1});sampled=[]
            for pos in sample:
                row=expected[pos];res=s.get(f"{base}/chapters/{row['chapter_id']}",params={'snapshot_id':sid},timeout=12)
                res.raise_for_status();chapter=res.json()['chapter']
                text=chapter['text']
                if hashlib.sha256(text.encode()).hexdigest()!=row['text_hash'] or text!=row['text']:
                    raise ValueError(bid+' API/source text mismatch')
                if 'SmartLibAI — Ghi công' in text:raise ValueError(bid+' project notice in chapter')
                paras=chapter['paragraphs']
                if not paras or text!='\n\n'.join(p['text'] for p in paras):
                    raise ValueError(bid+' paragraph join mismatch')
                for p in paras:
                    if text[p['char_start']:p['char_end']]!=p['text']:
                        raise ValueError(bid+' paragraph offset mismatch')
                sampled.append({'chapter_id':row['chapter_id'],'position':pos+1,'paragraphs':len(paras),'characters':len(text)})
            checks.append({'book_id':bid,'title':book['title'],'chapters':len(items),'sampled':sampled})
        search=s.post(base+'/search',json={'q':'truyện gia đình','k':3,'snapshot_id':sid},timeout=35)
        recommend=s.post(base+'/recommend',json={'seed_book_ids':['SLB_B0001'],'k':3,'snapshot_id':sid},timeout=35)
        search.raise_for_status();recommend.raise_for_status()
        sr=search.json();rr=recommend.json()
        if not sr['items'] or not rr['items']:raise ValueError('Search or Recommendation empty')
        result={'checked_at':datetime.now(timezone.utc).isoformat(timespec='seconds'),
                'snapshot_id':sid,'sqlite_integrity':'ok','foreign_keys':0,'health':health,
                'books':checks,'search_items':len(sr['items']),'recommend_items':len(rr['items'])}
        a.output.parent.mkdir(parents=True,exist_ok=True)
        a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print(json.dumps({'snapshot_id':sid,'books':len(checks),'sampled_chapters':sum(len(x['sampled']) for x in checks),
                          'search_items':len(sr['items']),'recommend_items':len(rr['items'])},ensure_ascii=False))
    finally:db.close()

if __name__=='__main__':main()
