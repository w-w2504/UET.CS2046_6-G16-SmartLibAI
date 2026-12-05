"""Pin all twenty Sống mòn parts, including XIII omitted by the source TOC."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from cli import Cache, WikisourceAdapter, now, sha

ROMAN=('I','II','III','IV','V','VI','VII','VIII','IX','X','XI','XII','XIII',
       'XIV','XV','XVI','XVII','XVIII','XIX','XX')
PRIOR_REVISIONS=(33488,33487,33484,33490,33491,33493,166481,33496,33497,
                 33498,33499,33500,33425,33433,33435,33437,33444,33447,33449,33451)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--cache',type=Path,required=True);ap.add_argument('--output',type=Path,required=True)
    ap.add_argument('--delay',type=float,default=2.5);ap.add_argument('--offline',action='store_true')
    a=ap.parse_args();a.output.mkdir(parents=True,exist_ok=True)
    cache=Cache(a.cache,a.delay,20,2,a.offline);wiki=WikisourceAdapter();parts=[]
    for num,(roman,prior) in enumerate(zip(ROMAN,PRIOR_REVISIONS),1):
        page=f'Sống mòn/Phần_{roman}'
        row=wiki.detail(cache,{'wiki_page':page})
        text='\n\n'.join(row['root_text'])
        if row['root_chars']<1000 or not text:raise ValueError(f'Missing part {roman}')
        path=a.output/f'{num:02d}-{roman}.txt';path.write_text(text,encoding='utf-8')
        parts.append({'number':num,'roman':roman,'page':page,'revision':row['wiki_revision'],
                      'prior_revision':prior,'revision_unchanged':row['wiki_revision']==prior,
                      'paragraphs':row['root_paragraphs'],'chars':row['root_chars'],
                      'sha256':sha(text.encode()),'path':str(path),'start':row['root_start'],
                      'end':row['root_end'],'explicit_incomplete':row['explicit_incomplete']})
        print('PART',num,roman,row['root_chars'],flush=True)
    report={'generated_at':now(),'parts':parts,'total_chars':sum(p['chars'] for p in parts),
            'downloaded':cache.downloaded,'reused':cache.reused,
            'all_prior_revisions_match':all(p['revision_unchanged'] for p in parts),
            'source_manifest':list(cache.manifest.values())}
    (a.output/'preflight.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('DONE',len(parts),report['total_chars'],report['all_prior_revisions_match'],flush=True)

if __name__=='__main__':main()
