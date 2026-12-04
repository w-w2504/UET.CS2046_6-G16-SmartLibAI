"""Bounded, cached chapter preflight for a few shortlisted Wikisource works.

It records source coverage and exceptions; it never approves fidelity or rights.
"""
from __future__ import annotations
import argparse
from collections import Counter
import json
from pathlib import Path
import re
from urllib.parse import unquote

from cli import Cache, WikisourceAdapter, MOJIBAKE, NAV_TERMS, now, sha

DEFAULT_TITLES = ('Ai làm được', 'Anh phải sống', 'Cay đắng mùi đời')

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--input',type=Path,required=True)
    ap.add_argument('--output',type=Path,required=True)
    ap.add_argument('--titles',nargs='+',default=DEFAULT_TITLES)
    ap.add_argument('--max-pages',type=int,default=50)
    ap.add_argument('--max-depth',type=int,default=3)
    ap.add_argument('--delay',type=float,default=2.5)
    ap.add_argument('--timeout',type=float,default=20)
    ap.add_argument('--retries',type=int,default=2)
    ap.add_argument('--offline',action='store_true')
    ap.add_argument('--dry-run',action='store_true')
    args=ap.parse_args()
    candidates=[json.loads(line) for line in args.input.read_text(encoding='utf-8').splitlines() if line]
    chosen=[c for c in candidates if c['title'] in args.titles]
    if args.dry_run:
        print(json.dumps({'chosen':[c['title'] for c in chosen], 'max_pages':args.max_pages,'max_depth':args.max_depth},ensure_ascii=False));return
    args.output.mkdir(parents=True,exist_ok=True)
    cache=Cache(args.input.parent/'cache',args.delay,args.timeout,args.retries,args.offline)
    wiki=WikisourceAdapter(); results=[];budget=args.max_pages
    for c in chosen:
        source=next((s for s in c['sources'] if s['adapter']=='wikisource' and s.get('wiki_revision')),None)
        if not source:
            results.append({'title':c['title'],'book_id':c['book_id'],'status':'NO_WIKISOURCE_ROOT'});continue
        root=source['wiki_page'];queue=[(unquote(p.removeprefix('/wiki/')).replace('_',' '),1) for p in source.get('children',[])]
        seen={root};pages=[];errors=[]
        while queue and budget>0:
            page,depth=queue.pop(0)
            if page in seen:continue
            seen.add(page);budget-=1
            try:
                row=wiki.detail(cache,{'wiki_page':page})
                children=[(unquote(p.removeprefix('/wiki/')).replace('_',' '),depth+1) for p in row['children']]
                if children and depth<args.max_depth:queue.extend(children)
                text='\n\n'.join(row['root_text'])
                issues=[]
                if '\ufffd' in text:issues.append('replacement_character')
                if any(x in text for x in MOJIBAKE):issues.append('mojibake_pattern')
                if any(x in text.casefold() for x in NAV_TERMS):issues.append('navigation_or_project_notice')
                if re.search(r'(?m)\w-\n\w',text):issues.append('possible_broken_words')
                para_hashes=Counter(sha(x.encode()) for x in row['root_text'] if len(x)>80)
                dup=sum(n-1 for n in para_hashes.values() if n>1)
                if dup>max(5,len(row['root_text'])*0.06):issues.append('many_duplicate_paragraphs')
                if row['root_chars']<1500:issues.append('very_short_or_toc_page')
                item={'page':page,'depth':depth,'revision':row['wiki_revision'],'children':len(row['children']),
                      'paragraphs':row['root_paragraphs'],'characters':row['root_chars'],'start':row['root_start'],
                      'end':row['root_end'],'sha256':sha(text.encode()) if text else None,
                      'rights_notice':row['has_pd_notice'],'progress_tags':row['progress_tags'],
                      'explicit_incomplete':row['explicit_incomplete'],'duplicate_paragraphs':dup,'issues':issues}
                if text:
                    path=args.output/'text'/c['book_id']/(page.replace('/','__')+'.txt')
                    path.parent.mkdir(parents=True,exist_ok=True);path.write_text(text,encoding='utf-8')
                    item['path']=str(path)
                pages.append(item)
                print('PAGE',c['title'],len(pages),page,row['root_chars'],flush=True)
            except Exception as exc:
                errors.append({'page':page,'error':type(exc).__name__+': '+str(exc)[:160]})
                print('PAGE_ERROR',c['title'],page,str(exc)[:100],flush=True)
        results.append({'title':c['title'],'book_id':c['book_id'],'root':root,'root_revision':source['wiki_revision'],
                        'expected_root_children':len(source.get('children',[])),'pages':pages,
                        'body_pages':sum(p['characters']>=1500 for p in pages),
                        'body_characters':sum(p['characters'] for p in pages),
                        'unvisited':len(queue),'errors':errors,'review_required':True,
                        'quality_issues':sorted({i for p in pages for i in p['issues']})})
    report={'generated_at':now(),'remaining_page_budget':budget,'downloaded':cache.downloaded,
            'reused':cache.reused,'works':results,'source_manifest':list(cache.manifest.values())}
    (args.output/'deep_preflight.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    (args.output/'source_manifest.json').write_text(json.dumps({'generated_at':now(),'files':list(cache.manifest.values())},
                                                      ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('DONE',[(x['title'],x.get('body_pages'),x.get('unvisited')) for x in results],flush=True)

if __name__=='__main__':main()
