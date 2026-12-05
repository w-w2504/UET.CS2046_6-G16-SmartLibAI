"""Build a ten-work, local-only Reader staging snapshot from pinned source pages.

Six new works stay QUALITY_REVIEW_PENDING until a reader accepts their quality.
Only the catalog fulltext flag, chapters/paragraphs and source provenance change.
"""
from __future__ import annotations
import argparse
from collections import Counter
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

NAMESPACE=uuid.UUID('8cd07250-fd22-49af-9f52-637383d49880')
SIX={
    'Sợi tóc':('B_a05863b4-54fc-48a5-883f-826f06cb96e2','Sợi tóc (truyện ngắn)','1942; Nxb Đời nay, Hà Nội; truyện ngắn rút từ tập Sợi tóc'),
    'Anh phải sống':('B_07ec13f8-396a-4f20-a33e-d1dfcd3cd7a8','Anh phải sống','1934; tập truyện ngắn của Nhất Linh và Khái Hưng'),
    'Sống mòn':('SLB_B0005','Sống mòn','viết năm 1944; bản Wikisource 20 phần'),
    'Hai Thà cưới vợ':('B_88ecc589-bf4f-4521-8fa6-f1157931c797','Hai Thà cưới vợ','1944; Hồ Biểu Chánh'),
    'Thầy Chung trúng số':('B_ece10aa1-7984-446c-90c8-b2f1d81704e3','Thầy Chung trúng số','1944; Hồ Biểu Chánh'),
    'Dây oan':('B_67af733c-b8eb-462c-8e32-d22924b8f640','Dây oan','1935; Hồ Biểu Chánh'),
}
EPUB_URL='https://van-hoc.pages.dev/epub/thach-lam-soi-toc.epub'
EPUB_SHA='2e45379d165da30316e559ac522a091ef695efaa3f73ca90c4896b942670f494'

def sha_file(path:Path)->str:return hashlib.sha256(path.read_bytes()).hexdigest()
def sha_text(value:str)->str:return hashlib.sha256(value.encode()).hexdigest()
def uid(prefix:str,key:str)->str:return f'{prefix}_{uuid.uuid5(NAMESPACE,key)}'
def read(path:Path):return json.loads(path.read_text(encoding='utf-8'))

def load_sources(report_root:Path):
    cache=Cache(report_root/'cache',0,10,0,offline=True);wiki=WikisourceAdapter()
    previous=read(report_root/'deep'/'deep_preflight.json')['works']+read(report_root/'deep-shortlist'/'deep_preflight.json')['works']
    by_title={item['title']:item for item in previous}
    song=read(report_root/'song-mon-pinned'/'preflight.json')
    if len(song['parts'])!=20 or not song['all_prior_revisions_match']:
        raise ValueError('Twenty pinned Sống mòn parts required')
    result={}
    for title,(book_id,root,edition) in SIX.items():
        root_row=wiki.detail(cache,{'wiki_page':root})
        if title=='Sợi tóc':
            author=wiki.detail(cache,{'wiki_page':'Tác gia:Thạch Lam'})
            if not author['has_pd_notice']:raise ValueError('Sợi tóc public-domain author notice missing')
            talk_revision,_=cache.wiki('Thảo luận:Sợi tóc (truyện ngắn)')
            if root_row['wiki_revision']!=204927 or talk_revision!=151603:
                raise ValueError('Sợi tóc source/edition pin changed')
            raw=cache.get(EPUB_URL,binary=True)
            if hashlib.sha256(raw).hexdigest()!=EPUB_SHA:raise ValueError('Sợi tóc EPUB pin changed')
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                epub=txt_blocks(BeautifulSoup(archive.read('EPUB/text/ch001.xhtml'),'html.parser').body)
            paragraphs=root_row['root_text']
            compared=[p for p in paragraphs if p!='*']
            if epub[0]!='Sợi tóc' or len(compared)!=75 or [p.replace('\n',' ') for p in epub[1:]]!=[p.replace('\n',' ') for p in compared]:
                raise ValueError('Sợi tóc full EPUB/source prose mismatch')
            pages=[{'page':root,'revision':root_row['wiki_revision'],'paragraphs':paragraphs,
                    'title':'Sợi tóc','expected_hash':sha_text('\n\n'.join(paragraphs))}]
            evidence='Wikisource story rev 204927; talk rev 151603 names the 1942 edition and says complete; all 75 prose blocks match cached EPUB after newline normalization; one source separator retained.'
            rights_source='Wikisource Thạch Lam author page public-domain notice; site text CC BY-SA. '
        else:
            if not root_row['has_pd_notice']:raise ValueError(f'{title} public-domain notice missing')
            rights_source='Wikisource work page public-domain notice; site text CC BY-SA. '
            if title=='Sống mòn':
                rows=song['parts']
                pages=[]
                for item in rows:
                    page=item['page'];parsed=wiki.detail(cache,{'wiki_page':page})
                    paragraphs=parsed['root_text']
                    if parsed['wiki_revision']!=item['revision'] or sha_text('\n\n'.join(paragraphs))!=item['sha256']:
                        raise ValueError('Sống mòn pinned part changed: '+page)
                    pages.append({'page':page,'revision':item['revision'],'paragraphs':paragraphs,
                                  'title':'Phần '+str(item['number']),'expected_hash':item['sha256']})
                evidence='All 20 pinned Wikisource parts, including XIII omitted by root TOC; prior EPUB comparison matched 17/20 exactly and found only three small marker/spacing differences. Source text used directly.'
            else:
                record=by_title[title]
                if record['errors'] or record['unvisited'] or record['expected_root_children']!=len(record['pages']):
                    raise ValueError(title+' linked chapters incomplete')
                if root_row['wiki_revision']!=record['root_revision']:
                    raise ValueError(title+' root revision changed')
                pages=[]
                for item in record['pages']:
                    parsed=wiki.detail(cache,{'wiki_page':item['page']})
                    paragraphs=parsed['root_text']
                    if parsed['wiki_revision']!=item['revision'] or sha_text('\n\n'.join(paragraphs))!=item['sha256']:
                        raise ValueError(title+' pinned chapter changed: '+item['page'])
                    pages.append({'page':item['page'],'revision':item['revision'],'paragraphs':paragraphs,
                                  'title':item['page'].split('/')[-1],'expected_hash':item['sha256']})
                evidence=f"All {len(pages)} root-linked sections pinned by revision and hash; opening/ending and text heuristics checked."
        if not pages or any(not p['paragraphs'] for p in pages):raise ValueError(title+' empty chapter')
        text='\n\n'.join('\n\n'.join(p['paragraphs']) for p in pages)
        if '\ufffd' in text or 'SmartLibAI — Ghi công' in text:raise ValueError(title+' invalid chapter text')
        hashes=Counter(sha_text(p) for page in pages for p in page['paragraphs'] if len(p)>80)
        duplicates=sum(n-1 for n in hashes.values() if n>1)
        if duplicates>max(5,sum(len(p['paragraphs']) for p in pages)*0.06):
            raise ValueError(title+' many repeated paragraphs')
        result[title]={'book_id':book_id,'root':root,'root_revision':root_row['wiki_revision'],
                       'edition':edition,'rights_source':rights_source,'evidence':evidence,
                       'pages':pages,'characters':len(text),'duplicate_paragraphs':duplicates}
    return result

def build(source:Path,output:Path,report_root:Path):
    source=source.resolve();output=output.absolute()
    if output.exists():raise FileExistsError(output)
    works=load_sources(report_root)
    proof=validate_snapshot_directory(source);manifest=proof['manifest']
    if manifest['counts']['fulltext_work_count']!=4 or manifest['counts']['vector_count']!={'books':306}:
        raise ValueError('Expected four accepted works and 306 unchanged book vectors')
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.reader-completion-',dir=output.parent) as temp:
        stage=Path(temp)/output.name;stage.mkdir()
        for entry in manifest['files']:
            src=source/entry['path'];dst=stage/entry['path'];dst.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(src,dst)
            if sha_file(dst)!=entry['sha256']:raise ValueError('Source file copy mismatch')
        db=sqlite3.connect(stage/'catalog.sqlite')
        try:
            db.execute('PRAGMA foreign_keys=ON');db.execute('BEGIN');db.execute('PRAGMA defer_foreign_keys=ON')
            baseline={x[0]:(x[1],x[2]) for x in db.execute('SELECT book_id,title,summary FROM books')}
            sid=output.name;now=datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')
            inserted=[]
            for title,work in works.items():
                bid=work['book_id']
                if db.execute('SELECT has_fulltext FROM books WHERE book_id=?',(bid,)).fetchone()!=(0,):
                    raise ValueError(title+' already enabled')
                for order,page in enumerate(work['pages'],1):
                    cid=uid('H',f"{bid}|{page['page']}|{page['revision']}")
                    paragraphs=page['paragraphs'];text='\n\n'.join(paragraphs)
                    db.execute('INSERT INTO chapters VALUES (?,?,?,?,?,?,?)',
                               (sid,cid,bid,order,page['title'],text,sha_text(text)))
                    offset=0
                    for po,p in enumerate(paragraphs,1):
                        pid=uid('P',f'{cid}|{po}|{sha_text(p)}')
                        db.execute('INSERT INTO paragraphs VALUES (?,?,?,?,?,?,?)',
                                   (sid,pid,cid,po,p,offset,offset+len(p)))
                        offset+=len(p)+2
                url='https://vi.wikisource.org/wiki/'+work['root'].replace(' ','_')+'?oldid='+str(work['root_revision'])
                note=('QUALITY_REVIEW_PENDING — '+work['edition']+'. '+work['evidence']+
                      ' Reader source text keeps original spelling; project attribution is stored here, outside chapters.')
                rights=(work['rights_source']+
                        'Local Reader staging only, with source URL and attribution shown separately; '
                        'user quality acceptance and broader release rights are not asserted.')
                db.execute('INSERT INTO sources VALUES (?,?,?,?,?,?,?,?,?,?)',
                           (sid,uid('R',f'{bid}|{work["root_revision"]}|staging'),bid,'fulltext',url,note,
                            'approved',rights,now,'source-evidence-local-staging'))
                db.execute('UPDATE books SET has_fulltext=1 WHERE book_id=?',(bid,))
                inserted.append({'title':title,'book_id':bid,'chapters':len(work['pages']),
                                 'paragraphs':sum(len(p['paragraphs']) for p in work['pages']),
                                 'characters':work['characters'],'first_chapter_id':uid('H',f"{bid}|{work['pages'][0]['page']}|{work['pages'][0]['revision']}"),
                                 'source_url':url,'quality_status':'QUALITY_REVIEW_PENDING'})
            for table in TABLES:db.execute(f'UPDATE {table} SET snapshot_id=?',(sid,))
            if baseline!={x[0]:(x[1],x[2]) for x in db.execute('SELECT book_id,title,summary FROM books')}:
                raise ValueError('Book metadata or summary changed')
            if db.execute('PRAGMA foreign_key_check').fetchall():raise ValueError('Foreign key failure')
            mapping=[dict(zip(('snapshot_id','index_name','row_id','object_id','content_hash'),x)) for x in db.execute('SELECT * FROM vector_mapping ORDER BY index_name,row_id')]
            counts={'book_count':db.execute('SELECT count(*) FROM books').fetchone()[0],
                    'work_count':db.execute('SELECT count(*) FROM works').fetchone()[0],
                    'fulltext_work_count':db.execute('SELECT count(DISTINCT work_id) FROM books WHERE has_fulltext=1').fetchone()[0]}
            if counts!={'book_count':306,'work_count':306,'fulltext_work_count':10}:raise ValueError('Ten-work scope failed')
            db.commit()
        finally:db.close()
        (stage/'mapping.jsonl').write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in mapping),encoding='utf-8',newline='\n')
        files=[{'path':x['path'],'sha256':sha_file(stage/x['path']),'size_bytes':(stage/x['path']).stat().st_size} for x in manifest['files']]
        manifest.update(snapshot_id=output.name,created_at=now,files=files,dataset_hash=dataset_hash(files))
        manifest['counts'].update(counts)
        (stage/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        validate_snapshot_directory(stage);stage.rename(output)
    if sha_file(source/'books.faiss')!=sha_file(output/'books.faiss'):raise ValueError('Book FAISS changed')
    return {'snapshot':str(output),'counts':counts,'new_works':inserted,
            'book_faiss_sha256':sha_file(output/'books.faiss')}

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--source',type=Path,required=True);ap.add_argument('--output',type=Path,required=True)
    ap.add_argument('--report-root',type=Path,required=True)
    args=ap.parse_args();print(json.dumps(build(args.source,args.output,args.report_root),ensure_ascii=False))
