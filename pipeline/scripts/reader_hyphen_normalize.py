"""Build Reader v3 with logged, conservative historical-hyphen modernization.

Source Wikisource HTML and v2 snapshot remain immutable. Only three requested
books change; names, dialogue dashes, numbers, foreign/uncertain forms stay put.
"""
from __future__ import annotations
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unicodedata

from ai_library.snapshot_validation import validate_snapshot_directory
from src.services.catalog import TABLES, dataset_hash
from reader_completion_snapshot import load_sources
from reader_hyphen_audit import BOOKS, occurrences

SAFE_CAPITALIZED={
    'hương-bảo','huơng-bảo','hưong-bảo','hượng-bảo','hường-bảo','hương-bảọ',
    'cai-thôn','chánh-bái','cai-tuần','chánh-bá','chảnh-bái',
    'hương-hảo','duyên-nợ','gia-đạo','mê-mẩn','thôn-trưởng',
    'tình-cờ','thình-lình','rõ-ràng','phóng-sự','xa-phu','bạc-hà','mèo-chó',
    'thẩm-án','hương-cả','biện-lý','hương-quản','trạng-sư',
}
VIET_BASE=set('abcdeghiklmno pqrstuvxyđ'.replace(' ',''))

def sha(path:Path):return hashlib.sha256(path.read_bytes()).hexdigest()
def sha_text(value:str):return hashlib.sha256(value.encode()).hexdigest()
def vietnamese_syllable(token:str)->bool:
    if len(token)<2 or not token.isalpha():return False
    for char in token.casefold():
        if char=='đ':continue
        base=unicodedata.normalize('NFD',char)[0]
        if base not in VIET_BASE:return False
    return True

def modernize(value:str,*,book_id:str,chapter_id:str,paragraph_id:str):
    chars=list(value);changes=[];skipped=Counter()
    for item in occurrences(value):
        a,b=item['left'],item['right'];pair=f'{a}-{b}'
        if not (vietnamese_syllable(a) and vietnamese_syllable(b)):
            skipped['not_two_vietnamese_syllables']+=1;continue
        if item['kind']=='lowercase_syllables':rule='lowercase_vietnamese_syllables'
        elif item['kind']=='capitalized_or_name' and pair.casefold() in SAFE_CAPITALIZED:
            rule='reviewed_occupation_or_common_word'
        else:skipped[item['kind']]+=1;continue
        index=item['index'];chars[index]=' '
        changes.append({'book_id':book_id,'chapter_id':chapter_id,'paragraph_id':paragraph_id,
                        'char_offset_in_paragraph':index,'before':pair,'after':a+' '+b,'rule':rule,
                        'context_before':item['sample']})
    result=''.join(chars)
    if len(result)!=len(value) or any((x==y or x=='-' and y==' ') is False for x,y in zip(value,result)):
        raise ValueError('Unexpected character transformation')
    if result.count('\n')!=value.count('\n') or [x for x in value if x.isalnum()]!=[x for x in result if x.isalnum()]:
        raise ValueError('Words or line structure changed')
    return result,changes,skipped

def source_parity(db,report_root:Path):
    pinned=load_sources(report_root)
    for title,bid in BOOKS.items():
        pages=pinned[title]['pages']
        chapters=db.execute('SELECT chapter_id,order_no FROM chapters WHERE book_id=? ORDER BY order_no',(bid,)).fetchall()
        if len(chapters)!=len(pages):raise ValueError(title+' chapter count differs from pinned source')
        for (chapter_id,_),page in zip(chapters,pages):
            actual=[x[0] for x in db.execute('SELECT text FROM paragraphs WHERE chapter_id=? ORDER BY order_no',(chapter_id,))]
            if actual!=page['paragraphs']:
                raise ValueError(title+' v2 text differs from pinned Wikisource HTML')
    return {title:{'root_revision':pinned[title]['root_revision'],
                   'chapter_revisions':[p['revision'] for p in pinned[title]['pages']]}
            for title in BOOKS}

def prepare(db,report_root:Path):
    provenance=source_parity(db,report_root)
    report={'source_revisions':provenance,'books':{},'changes':[]}
    for title,bid in BOOKS.items():
        chapters=db.execute('SELECT chapter_id,order_no,title FROM chapters WHERE book_id=? ORDER BY order_no',(bid,)).fetchall()
        book_changes=[];skipped=Counter();before_chars=after_chars=before_paragraphs=0
        for chapter_id,_,_ in chapters:
            paragraphs=db.execute('SELECT paragraph_id,text FROM paragraphs WHERE chapter_id=? ORDER BY order_no',(chapter_id,)).fetchall()
            for paragraph_id,value in paragraphs:
                updated,changes,exceptions=modernize(value,book_id=bid,chapter_id=chapter_id,paragraph_id=paragraph_id)
                book_changes.extend(changes);skipped.update(exceptions)
                before_chars+=len(value);after_chars+=len(updated);before_paragraphs+=1
        report['books'][title]={'book_id':bid,'chapters':len(chapters),'paragraphs':before_paragraphs,
                                'characters_before':before_chars,'characters_after':after_chars,
                                'normalized_hyphens':len(book_changes),'skipped_hyphens':dict(skipped),
                                'examples':[{'before':x['before'],'after':x['after'],'rule':x['rule']}
                                            for x in book_changes[:12]]}
        report['changes'].extend(book_changes)
    return report

def build(source:Path,output:Path,report_root:Path,log_path:Path,dry_run:bool=False):
    source=source.resolve();output=output.absolute()
    if output.exists():raise FileExistsError(output)
    proof=validate_snapshot_directory(source);manifest=proof['manifest']
    if manifest['counts']['fulltext_work_count']!=10 or manifest['counts']['vector_count']!={'books':306}:
        raise ValueError('Expected validated ten-book source snapshot')
    with sqlite3.connect(source/'catalog.sqlite') as src:
        report=prepare(src,report_root)
    if dry_run:
        return {'dry_run':True,'counts':{k:v['normalized_hyphens'] for k,v in report['books'].items()}}
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.reader-hyphen-',dir=output.parent) as temp:
        stage=Path(temp)/output.name;stage.mkdir()
        for entry in manifest['files']:
            src=source/entry['path'];dst=stage/entry['path'];dst.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(src,dst)
            if sha(dst)!=entry['sha256']:raise ValueError('Copy mismatch')
        db=sqlite3.connect(stage/'catalog.sqlite')
        try:
            db.execute('PRAGMA foreign_keys=ON');db.execute('BEGIN');db.execute('PRAGMA defer_foreign_keys=ON')
            baseline={x[0]:(x[1],x[2]) for x in db.execute('SELECT book_id,title,summary FROM books')}
            accepted=[x[0] for x in db.execute('SELECT book_id FROM books WHERE has_fulltext=1') if x[0] not in BOOKS.values()]
            if len(accepted)!=7:raise ValueError('Expected seven user-accepted works')
            accepted_hashes={bid:db.execute('SELECT chapter_id,text_hash FROM chapters WHERE book_id=? ORDER BY order_no',(bid,)).fetchall() for bid in accepted}
            changed_by_para={}
            for change in report['changes']:
                changed_by_para.setdefault(change['paragraph_id'],[]).append(change)
            for pid,changes in changed_by_para.items():
                row=db.execute('SELECT text FROM paragraphs WHERE paragraph_id=?',(pid,)).fetchone()
                if row is None:raise ValueError('Missing paragraph in copied snapshot')
                chars=list(row[0])
                for change in changes:
                    offset=change['char_offset_in_paragraph']
                    if chars[offset]!='-':raise ValueError('Transformation offset changed')
                    chars[offset]=' '
                db.execute('UPDATE paragraphs SET text=? WHERE paragraph_id=?',(''.join(chars),pid))
            for title,bid in BOOKS.items():
                for (chapter_id,) in db.execute('SELECT chapter_id FROM chapters WHERE book_id=? ORDER BY order_no',(bid,)).fetchall():
                    paragraphs=db.execute('SELECT paragraph_id,text FROM paragraphs WHERE chapter_id=? ORDER BY order_no',(chapter_id,)).fetchall()
                    offset=0
                    for order,(pid,value) in enumerate(paragraphs,1):
                        db.execute('UPDATE paragraphs SET order_no=?,char_start=?,char_end=? WHERE paragraph_id=?',
                                   (order,offset,offset+len(value),pid))
                        offset+=len(value)+2
                    text='\n\n'.join(x[1] for x in paragraphs)
                    db.execute('UPDATE chapters SET text=?,text_hash=? WHERE chapter_id=?',(text,sha_text(text),chapter_id))
                note=(f' Reader v3: chuẩn hóa {report["books"][title]["normalized_hyphens"]} dấu gạch nối '
                      'giữa tiếng Việt theo quy tắc có log; giữ tên riêng, hội thoại, số và dạng chưa chắc chắn. '
                      'Văn bản Wikisource revision đã pin không đổi; QUALITY_REVIEW_PENDING.')
                db.execute("UPDATE sources SET source_note=source_note || ? WHERE book_id=? AND content_type='fulltext'",(note,bid))
            for table in TABLES:db.execute(f'UPDATE {table} SET snapshot_id=?',(output.name,))
            if baseline!={x[0]:(x[1],x[2]) for x in db.execute('SELECT book_id,title,summary FROM books')}:
                raise ValueError('Book metadata or summary changed')
            if db.execute('PRAGMA foreign_key_check').fetchall():raise ValueError('Foreign key failure')
            for bid,rows in accepted_hashes.items():
                if rows!=db.execute('SELECT chapter_id,text_hash FROM chapters WHERE book_id=? ORDER BY order_no',(bid,)).fetchall():
                    raise ValueError('User-accepted chapter changed')
            mapping=[dict(zip(('snapshot_id','index_name','row_id','object_id','content_hash'),x)) for x in db.execute('SELECT * FROM vector_mapping ORDER BY index_name,row_id')]
            counts={'book_count':db.execute('SELECT count(*) FROM books').fetchone()[0],
                    'work_count':db.execute('SELECT count(*) FROM works').fetchone()[0],
                    'fulltext_work_count':db.execute('SELECT count(DISTINCT work_id) FROM books WHERE has_fulltext=1').fetchone()[0]}
            if counts!={'book_count':306,'work_count':306,'fulltext_work_count':10}:raise ValueError('Scope changed')
            db.commit()
        finally:db.close()
        (stage/'mapping.jsonl').write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in mapping),encoding='utf-8',newline='\n')
        files=[{'path':x['path'],'sha256':sha(stage/x['path']),'size_bytes':(stage/x['path']).stat().st_size} for x in manifest['files']]
        manifest.update(snapshot_id=output.name,created_at=datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z'),
                        files=files,dataset_hash=dataset_hash(files))
        manifest['counts'].update(counts)
        (stage/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        validate_snapshot_directory(stage);stage.rename(output)
    if sha(source/'books.faiss')!=sha(output/'books.faiss'):raise ValueError('Book FAISS changed')
    report.update({'source_snapshot':source.name,'snapshot_id':output.name,
                   'generated_at':datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z'),
                   'books_faiss_sha256':sha(output/'books.faiss'),'seven_accepted_unchanged':True})
    log_path.parent.mkdir(parents=True,exist_ok=True)
    log_path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return {'snapshot':str(output),'normalized':{k:v['normalized_hyphens'] for k,v in report['books'].items()},
            'seven_accepted_unchanged':True,'log':str(log_path)}

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--source',type=Path,required=True);ap.add_argument('--output',type=Path,required=True)
    ap.add_argument('--report-root',type=Path,required=True);ap.add_argument('--log',type=Path,required=True)
    ap.add_argument('--dry-run',action='store_true')
    a=ap.parse_args();print(json.dumps(build(a.source,a.output,a.report_root,a.log,a.dry_run),ensure_ascii=False))
