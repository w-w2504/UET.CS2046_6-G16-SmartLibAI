"""Cached, rate-limited discovery of Vietnamese fulltext candidates.

Discovery and text heuristics never approve a source or its rights. No snapshots are changed.
"""
from __future__ import annotations
import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
from difflib import SequenceMatcher
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sqlite3
import time
import unicodedata
from urllib.parse import quote, unquote, urljoin, urlsplit
import xml.etree.ElementTree as ET
import zipfile

from bs4 import BeautifulSoup
import requests
from ai_library.text_utils import normalize_fulltext_content

UA = 'SmartLibAI-FulltextDiscovery/1.0 (local research; cached; no paid API)'
WIKI_API = 'https://vi.wikisource.org/w/api.php'
SITE = 'https://van-hoc.pages.dev/'
AUTHORS = ('Hồ Biểu Chánh', 'Khái Hưng', 'Thạch Lam', 'Nam Cao',
           'Vũ Trọng Phụng', 'Nhất Linh', 'Thế Lữ', 'Ngô Tất Tố')
MOJIBAKE = ('Ã¡', 'Ã¢', 'Ã©', 'Ãª', 'Ã¬', 'Ã²', 'Ã³', 'Ã´', 'Ã¹', 'Ä‘', 'Æ°', 'â€™', 'â€œ')
BLOCK_TERMS = ('chưa hoàn thành', 'chưa hoàn tất', 'thiếu trang', 'đang hiệu đính')
NAV_TERMS = ('wsexport_about', 'giới thiệu về bản điện tử này', 'smartlibai — ghi công',
             'next chapter', 'previous chapter', 'table of contents')

def now(): return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')
def sha(data): return hashlib.sha256(data).hexdigest()
def norm(s):
    s = unicodedata.normalize('NFD', s.casefold().replace('đ','d'))
    s = ''.join(c for c in s if unicodedata.category(c) != 'Mn')
    return re.sub(r'[^a-z0-9]+',' ',s).strip()
def short(s, n=140): return re.sub(r'\s+',' ',s).strip()[:n]

def txt_blocks(body):
    if body is None: return []
    for bad in body.select('script,style,nav,.ws-pagenum,.pagenum,.mw-editsection,.ws-noexport,.noprint'):
        bad.decompose()
    for br in body.find_all('br'): br.replace_with('\n')
    tags={'p','h1','h2','h3','h4','h5','h6','li','dt','dd','pre','blockquote','td','th'}
    selected=[]
    for node in body.find_all(list(tags)):
        if any(parent in selected for parent in node.parents): continue
        if node.name in {'td','th','li','blockquote'} and node.find(['p','li','h1','h2','h3','h4']): continue
        text=normalize_fulltext_content(node.get_text())
        if text.strip(): selected.append(node)
    return [normalize_fulltext_content(n.get_text()).strip() for n in selected]

class Cache:
    def __init__(self, root, delay, timeout, retries, offline=False):
        self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True)
        self.delay=delay;self.timeout=timeout;self.retries=retries;self.offline=offline
        self.session=requests.Session();self.session.headers.update({'User-Agent':UA})
        self.last=0.0;self.manifest={};self.downloaded=0;self.reused=0
    def get(self, url, params=None, binary=False):
        key=url if not params else url+'?'+requests.Request('GET',url,params=params).prepare().url.split('?',1)[1]
        stem=sha(key.encode());path=self.root/(stem+('.bin' if binary else '.html'));meta=self.root/(stem+'.json')
        if path.exists() and meta.exists():
            info=json.loads(meta.read_text(encoding='utf-8'));data=path.read_bytes()
            if info.get('sha256')==sha(data) and info.get('url')==key:
                info['cache_path']=str(path)
                self.manifest[key]=info;self.reused+=1;return data
        if self.offline: raise FileNotFoundError('No valid cache: '+key)
        error=None
        for attempt in range(self.retries+1):
            pause=self.delay-(time.monotonic()-self.last)
            if pause>0:time.sleep(pause)
            try:
                response=self.session.get(url,params=params,timeout=self.timeout)
                self.last=time.monotonic()
                if response.status_code in (429,500,502,503,504):
                    error=RuntimeError(f'HTTP {response.status_code}: {key}')
                    wait=min(10,max(1,int(response.headers.get('Retry-After','2'))))
                    time.sleep(wait*(attempt+1));continue
                response.raise_for_status();data=response.content
                info={'url':key,'final_url':response.url,'sha256':sha(data),'bytes':len(data),
                      'fetched_at':now(),'content_type':response.headers.get('Content-Type',''),
                      'cache_path':str(path)}
                path.write_bytes(data);meta.write_text(json.dumps(info,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
                self.manifest[key]=info;self.downloaded+=1;return data
            except (requests.RequestException,RuntimeError) as exc:
                error=exc;time.sleep(min(6,2*(attempt+1)))
        raise RuntimeError(str(error))
    def wiki(self, page):
        data=self.get(WIKI_API,{'action':'parse','page':page,'prop':'text|revid','format':'json'})
        obj=json.loads(data)
        if 'parse' not in obj:raise ValueError(f"Wiki page missing: {page}: {obj.get('error',{}).get('code')}")
        return obj['parse']['revid'],BeautifulSoup(obj['parse']['text']['*'],'html.parser')

class VanHocAdapter:
    name='van-hoc'
    def collect(self,cache):
        soup=BeautifulSoup(cache.get(SITE),'html.parser');rows=[]
        for section in soup.select('section'):
            heading=section.find('h2')
            if not heading:continue
            author=heading.get_text(' ',strip=True)
            for li in section.select('li'):
                a=li.find('a',href=True)
                if not a or not a['href'].startswith('/') or a['href'].count('/')<3:continue
                rows.append({'title':a.get_text(' ',strip=True),'author':author,'url':urljoin(SITE,a['href']),
                             'hint':li.get_text(' ',strip=True),'adapter':self.name})
        return rows
    def detail(self,cache,row):
        soup=BeautifulSoup(cache.get(row['url']),'html.parser')
        epub=next((urljoin(row['url'],a['href']) for a in soup.select('a[href]') if '.epub' in a['href'].lower()),None)
        leading=short(soup.get_text(' ',strip=True),700)
        return {'epub_url':epub,'page_note':leading,'page_has_wikisource_claim':'wikisource' in norm(leading),
                'page_has_pd_claim':'pham vi cong cong' in norm(leading),
                'page_has_edition':bool(re.search(r'\b(18|19|20)\d{2}\b',leading))}

class WikisourceAdapter:
    name='wikisource'
    def collect(self,cache,authors=AUTHORS):
        rows=[]
        for author in authors:
            try:revision,soup=cache.wiki('Tác gia:'+author)
            except Exception as exc:print('AUTHOR_ERROR',author,type(exc).__name__,str(exc)[:110],flush=True);continue
            for a in soup.select('a[href]'):
                href=unquote(a['href'])
                if not href.startswith('/wiki/') or ':' in href[6:] or '#' in href:continue
                title=a.get_text(' ',strip=True)
                if not title or len(title)>140:continue
                rows.append({'title':title,'author':author,'url':urljoin('https://vi.wikisource.org',a['href']),
                             'wiki_page':href[6:].replace('_',' '),'author_revision':revision,'adapter':self.name})
        return rows
    def detail(self,cache,row):
        revision,soup=cache.wiki(row['wiki_page'])
        content=soup.select_one('.mw-parser-output') or soup
        prose=content.select_one('.prose') or content.select_one('.prp-pages-output')
        full=content.get_text(' ',strip=True)
        root=row['wiki_page'].replace(' ','_')+'/'
        children=[]
        for a in content.select('a[href]'):
            href=unquote(a['href'])
            if href.startswith('/wiki/'+root) and href not in children:children.append(href)
        rights_text=' '.join(x.get_text(' ',strip=True) for x in content.select('.licenseContainer,.licenseBanner'))
        has_pd=('phạm vi công cộng' in rights_text.casefold() or 'public domain' in rights_text.casefold())
        progress=re.findall(r'(?<!\d)(?:25|50|75|100)%',full)
        incomplete=any(t in full.casefold() for t in BLOCK_TERMS)
        paragraphs=txt_blocks(BeautifulSoup(str(prose),'html.parser')) if prose else []
        return {'wiki_revision':revision,'children':children,'child_count':len(children),'root_paragraphs':len(paragraphs),
                'root_chars':sum(len(x) for x in paragraphs),'root_start':short(paragraphs[0]) if paragraphs else '',
                'root_end':short(paragraphs[-1]) if paragraphs else '',
                'has_pd_notice':has_pd,'license_excerpt':short(rights_text,320),'progress_tags':progress,
                'explicit_incomplete':incomplete,'root_text':paragraphs}

def inspect_epub(data):
    issues=[]
    if not zipfile.is_zipfile(__import__('io').BytesIO(data)):
        return {'valid':False,'issues':['invalid_zip']}
    with zipfile.ZipFile(__import__('io').BytesIO(data)) as z:
        bad=z.testzip()
        if bad:issues.append('zip_crc:'+bad)
        container=ET.fromstring(z.read('META-INF/container.xml'))
        op=container.find('.//{*}rootfile').attrib['full-path']
        package=ET.fromstring(z.read(op))
        meta=package.find('.//{*}metadata')
        md={}
        for x in meta:
            key=x.tag.rsplit('}',1)[-1]
            if key in ('title','creator','language','date','publisher','rights','identifier'):
                md.setdefault(key,[]).append((x.text or '').strip())
        items={x.attrib['id']:x.attrib for x in package.findall('.//{*}manifest/{*}item')}
        spine=[];docs=[]
        for ref in package.findall('.//{*}spine/{*}itemref'):
            x=items[ref.attrib['idref']];href=x['href'];path=str(PurePosixPath(op).parent/href)
            spine.append({'id':ref.attrib['idref'],'href':href,'media_type':x.get('media-type')})
            if not href.endswith(('.xhtml','.html')):continue
            soup=BeautifulSoup(z.read(path),'html.parser')
            text=txt_blocks(soup.body)
            lower=norm(href+' '+(soup.title.get_text(' ',strip=True) if soup.title else ''))
            nav=bool(soup.select('nav[epub\\:type],nav')) or any(x in lower for x in ('title_page','nav.xhtml','wsexport_about','cover.xhtml'))
            docs.append({'path':path,'title':soup.title.get_text(' ',strip=True) if soup.title else PurePosixPath(href).stem,
                         'navigation':nav,'paragraphs':len(text),'chars':sum(len(t) for t in text),
                         'start':short(text[0]) if text else '', 'end':short(text[-1]) if text else '',
                         'text_sha256':sha('\n\n'.join(text).encode()),'text':text})
        body=[d for d in docs if not d['navigation'] and d['chars']>0]
        joined='\n\n'.join('\n\n'.join(d['text']) for d in body)
        para=[p for d in body for p in d['text']]
        counts=Counter(sha(p.encode()) for p in para if len(p)>80)
        duplicate_paras=sum(v-1 for v in counts.values() if v>1)
        chapter_hashes=Counter(d['text_sha256'] for d in body)
        if '\ufffd' in joined:issues.append('replacement_character')
        if any(x in joined for x in MOJIBAKE):issues.append('mojibake_pattern')
        if duplicate_paras>max(5,len(para)*0.06):issues.append('many_duplicate_paragraphs')
        if any(v>1 for v in chapter_hashes.values()):issues.append('duplicate_chapter')
        if len(joined)<1500:issues.append('very_short_text')
        if any(x in joined.casefold() for x in NAV_TERMS):issues.append('navigation_or_project_notice')
        if re.search(r'(?m)\w-\n\w',joined):issues.append('possible_broken_words')
        return {'valid':not bad,'opf':op,'metadata':md,'manifest_items':len(items),'spine_items':len(spine),
                'toc_items':sum(1 for x in items.values() if 'nav' in x.get('properties','') or 'ncx' in x.get('media-type','')),
                'documents':len(body),'paragraphs':len(para),'characters':len(joined),
                'start':short(body[0]['start']) if body else '', 'end':short(body[-1]['end']) if body else '',
                'duplicate_paragraphs':duplicate_paras,'issues':issues,'document_summaries':[
                    {k:v for k,v in d.items() if k!='text'} for d in body]}

def match_inventory(catalog,inventory,work_ids):
    byauthor={}
    for book in catalog:
        for author in book['authors']:
            byauthor.setdefault(norm(author),[]).append(book)
    matches=[];seen=set()
    for row in inventory:
        candidates=byauthor.get(norm(row['author']),[])
        if not candidates:continue
        exact=[b for b in candidates if norm(b['title'])==norm(row['title'])]
        if exact:
            book=exact[0];kind='exact';score=1.0
        else:
            choices=sorted(((SequenceMatcher(None,norm(b['title']),norm(row['title'])).ratio(),b) for b in candidates),key=lambda x:-x[0])
            if not choices or choices[0][0]<0.84:continue
            score,book=choices[0];kind='fuzzy'
        if book['has_fulltext']:continue
        key=(book['book_id'],row['url'])
        if key in seen:continue
        seen.add(key)
        matches.append({**row,'book_id':book['book_id'],'work_id':work_ids[book['book_id']],
                        'catalog_title':book['title'],'catalog_authors':book['authors'],'match_kind':kind,'match_score':round(score,4)})
    return matches

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--catalog',type=Path,required=True);ap.add_argument('--sqlite',type=Path,required=True)
    ap.add_argument('--output',type=Path,required=True);ap.add_argument('--cache',type=Path)
    ap.add_argument('--dry-run',action='store_true');ap.add_argument('--offline',action='store_true')
    ap.add_argument('--delay',type=float,default=0.8);ap.add_argument('--timeout',type=float,default=20)
    ap.add_argument('--retries',type=int,default=2);ap.add_argument('--inspect-limit',type=int,default=55)
    ap.add_argument('--epub-limit',type=int,default=12);ap.add_argument('--author-limit',type=int,default=8)
    args=ap.parse_args();catalog=json.loads(args.catalog.read_text(encoding='utf-8'))
    if len(catalog)!=306:raise ValueError('Expected cached 306-book inventory')
    with sqlite3.connect(args.sqlite) as db:
        work_ids=dict(db.execute('SELECT book_id,work_id FROM books'))
    if set(work_ids)!={x['book_id'] for x in catalog}:raise ValueError('Catalog inventory and SQLite differ')
    if args.dry_run:
        print(json.dumps({'status':'dry_run','catalog_books':len(catalog),'authors':AUTHORS[:args.author_limit],
                          'adapters':['van-hoc homepage','MediaWiki author parse API'],'inspect_limit':args.inspect_limit,
                          'epub_limit':args.epub_limit,'output':str(args.output)},ensure_ascii=False));return
    output=args.output;output.mkdir(parents=True,exist_ok=True)
    cache=Cache(args.cache or output/'cache',args.delay,args.timeout,args.retries,args.offline)
    vh=VanHocAdapter();wiki=WikisourceAdapter();inventory=vh.collect(cache)+wiki.collect(cache,AUTHORS[:args.author_limit])
    matches=match_inventory(catalog,inventory,work_ids)
    grouped={}
    for row in matches:
        entry=grouped.setdefault(row['book_id'],{'book_id':row['book_id'],'work_id':row['work_id'],
            'title':row['catalog_title'],'authors':row['catalog_authors'],'sources':[],'match_kind':row['match_kind'],
            'match_score':row['match_score']})
        entry['sources'].append({k:v for k,v in row.items() if k not in ('book_id','work_id','catalog_title','catalog_authors','match_kind','match_score')})
        if row['match_kind']=='exact':entry['match_kind']='exact';entry['match_score']=1.0
    candidates=list(grouped.values())
    candidates.sort(key=lambda c:(c['match_kind']!='exact',-len(c['sources']),c['title']))
    print('INVENTORY',len(inventory),'MATCHES',len(candidates),'EXACT',sum(x['match_kind']=='exact' for x in candidates),flush=True)
    inspection=[];errors=[];epubs=0
    for ix,c in enumerate(candidates[:args.inspect_limit],1):
        for source in c['sources']:
            try:
                if source['adapter']=='van-hoc':
                    detail=vh.detail(cache,source);source.update(detail)
                    if detail['epub_url'] and epubs<args.epub_limit:
                        raw=cache.get(detail['epub_url'],binary=True);source['epub_sha256']=sha(raw)
                        source['epub_inspection']=inspect_epub(raw);epubs+=1
                else:
                    detail=wiki.detail(cache,source);source.update({k:v for k,v in detail.items() if k!='root_text'})
                    if detail['root_text']:
                        text='\n\n'.join(detail['root_text']);p=output/'sources'/c['book_id'];p.mkdir(parents=True,exist_ok=True)
                        f=p/('wikisource-root-'+str(detail['wiki_revision'])+'.txt')
                        if not f.exists():f.write_text(text,encoding='utf-8')
                        source['root_text_sha256']=sha(text.encode());source['root_text_path']=str(f)
                inspection.append(c['book_id'])
            except Exception as exc:
                source['inspection_error']=type(exc).__name__+': '+str(exc)[:170]
                errors.append({'book_id':c['book_id'],'url':source['url'],'error':source['inspection_error']})
        print('INSPECT',ix,'/',min(len(candidates),args.inspect_limit),c['book_id'],c['title'],flush=True)
    # Rank, preserving mandatory gates. No automated acceptance/rights approval.
    for c in candidates:
        sources=c['sources'];epub=next((s.get('epub_inspection') for s in sources if s.get('epub_inspection')),None)
        wk=next((s for s in sources if s['adapter']=='wikisource' and 'wiki_revision' in s),None)
        explicit_incomplete=bool(wk and wk.get('explicit_incomplete'))
        rights=bool(wk and wk.get('has_pd_notice')) or any(s.get('page_has_pd_claim') for s in sources)
        identity=c['match_kind']=='exact'
        text=bool((epub and epub.get('valid') and epub.get('characters',0)>1500) or (wk and wk.get('root_chars',0)>1500))
        quality_issues=list(epub.get('issues',[])) if epub else []
        if wk and wk.get('progress_tags') and any(x in ('25%','50%','75%') for x in wk['progress_tags']):quality_issues.append('wikisource_proofread_progress_needs_review')
        if wk and epub:
            epub_parts=sum(bool(re.match(r'^Phần\s+\d+\b',d['start'])) for d in epub['document_summaries'])
            if epub_parts and wk.get('child_count')!=epub_parts:
                quality_issues.append('source_toc_count_mismatch')
        if rights and not (wk and wk.get('has_pd_notice')):
            quality_issues.append('derived_site_rights_claim_only')
        score=round(40*c['match_score']+15*bool(epub and epub.get('valid'))+12*text+10*rights+8*bool(wk)+
                    5*bool(epub and epub.get('documents',0)>1)-5*len(quality_issues),1)
        c['score']=score;c['quality_issues']=quality_issues
        c['gates']={'identity':identity,'rights_evidence':rights,'text_obtained':text,
                    'not_explicitly_incomplete':not explicit_incomplete,'source_version_pinned':bool(epub or wk),
                    'completeness_verified':False}
        if not identity:c['status']='NEEDS_REVIEW';c['reason']='Fuzzy title match; identity requires human verification'
        elif explicit_incomplete:c['status']='BLOCKED';c['reason']='Source explicitly marks text incomplete'
        elif not rights:c['status']='BLOCKED';c['reason']='No explicit rights evidence on inspected source'
        elif not text:c['status']='NEEDS_REVIEW';c['reason']='Full body not yet obtained; root may contain only TOC'
        elif quality_issues:c['status']='NEEDS_REVIEW';c['reason']='Quality/proofread flags require source comparison'
        else:c['status']='READY_FOR_VERIFICATION';c['reason']='Automated preflight only; rights and fidelity are not approved'
    candidates.sort(key=lambda c:(c['status']!='READY_FOR_VERIFICATION',-c['score'],c['title']))
    def write_json(path,obj):path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    (output/'candidates.jsonl').write_text(''.join(json.dumps(c,ensure_ascii=False)+'\n' for c in candidates),encoding='utf-8')
    with (output/'ranked_candidates.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=['rank','book_id','work_id','title','authors','status','score','match_kind','reason','source_count','epub_documents','epub_characters','wiki_children','quality_issues'])
        w.writeheader()
        for i,c in enumerate(candidates,1):
            e=next((s['epub_inspection'] for s in c['sources'] if s.get('epub_inspection')),{})
            wk=next((s for s in c['sources'] if s['adapter']=='wikisource' and 'wiki_revision' in s),{})
            w.writerow({'rank':i,'book_id':c['book_id'],'work_id':c['work_id'],'title':c['title'],'authors':' / '.join(c['authors']),
                        'status':c['status'],'score':c['score'],'match_kind':c['match_kind'],'reason':c['reason'],
                        'source_count':len(c['sources']),'epub_documents':e.get('documents'),'epub_characters':e.get('characters'),
                        'wiki_children':wk.get('child_count'),'quality_issues':'; '.join(c['quality_issues'])})
    write_json(output/'source_manifest.json',{'generated_at':now(),'downloaded':cache.downloaded,'reused':cache.reused,'files':list(cache.manifest.values())})
    write_json(output/'quality_report.json',{'generated_at':now(),'counts':dict(Counter(c['status'] for c in candidates)),
        'inspected_books':len(set(inspection)),'epub_downloads':epubs,'errors':errors,
        'top_candidates':[{'book_id':c['book_id'],'title':c['title'],'status':c['status'],'score':c['score'],
                           'issues':c['quality_issues'],'gates':c['gates']} for c in candidates[:25]]})
    write_json(output/'blocked_candidates.json',[c for c in candidates if c['status'] in ('BLOCKED','REJECTED')])
    counts=Counter(c['status'] for c in candidates)
    top='\n'.join(f"| {c['title']} | `{c['book_id']}` | {c['status']} | {c['score']} | {c['reason']} |" for c in candidates[:20])
    (output/'SUMMARY.md').write_text(f"# Fulltext discovery — {now()}\n\nCatalog: 306; source inventory: {len(inventory)}; candidate works: {len(candidates)} (exact {sum(c['match_kind']=='exact' for c in candidates)}). Downloaded {cache.downloaded} files, reused {cache.reused}, EPUB inspected {epubs}.\n\nStatuses: {dict(counts)}. `READY_FOR_VERIFICATION` is a research queue, not permission to import or a rights approval. Source page availability, public-domain notice and EPUB integrity do not by themselves prove the full original edition.\n\n| Title | book_id | Status | Score | Reason |\n|---|---|---|---:|---|\n{top}\n\nErrors: {len(errors)}; see `quality_report.json`. Full source URL, revision, hashes and EPUB OPF/spine metrics are in `candidates.jsonl` and `source_manifest.json`. Next: independently verify 4–6 top fulltexts and their rights/edition, then stage only approved works with RAG off. No snapshot, embedding, FAISS, Search or Recommendation changed.\n",encoding='utf-8')
    print('DONE',len(candidates),dict(counts),'downloads',cache.downloaded,'reused',cache.reused,'epubs',epubs,flush=True)

if __name__=='__main__':main()
