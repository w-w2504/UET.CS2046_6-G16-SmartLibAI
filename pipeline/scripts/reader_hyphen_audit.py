"""Count ASCII hyphen usage in the three Reader works needing modernization."""
from __future__ import annotations
from collections import Counter
import json
from pathlib import Path
import sqlite3

BOOKS={
 'Hai Thà cưới vợ':'B_88ecc589-bf4f-4521-8fa6-f1157931c797',
 'Thầy Chung trúng số':'B_ece10aa1-7984-446c-90c8-b2f1d81704e3',
 'Dây oan':'B_67af733c-b8eb-462c-8e32-d22924b8f640',
}
def occurrences(text):
    for index,char in enumerate(text):
        if char!='-':continue
        start=index
        while start>0 and text[start-1].isalpha():start-=1
        end=index+1
        while end<len(text) and text[end].isalpha():end+=1
        a=text[start:index];b=text[index+1:end]
        if not a or not b:kind='boundary_or_punctuation'
        elif a[0].isupper() or b[0].isupper():kind='capitalized_or_name'
        elif min(len(a),len(b))<2:kind='single_letter'
        elif any(c.casefold() in 'fjwz' for c in a+b):kind='possible_foreign'
        else:kind='lowercase_syllables'
        yield {'index':index,'left':a,'right':b,'kind':kind,
               'sample':text[max(0,index-35):min(len(text),index+36)].replace('\n',' ')}

def audit(snapshot:Path):
    db=sqlite3.connect(snapshot/'catalog.sqlite')
    result={}
    try:
        for title,bid in BOOKS.items():
            rows=db.execute('SELECT chapter_id,order_no,title,text FROM chapters WHERE book_id=? ORDER BY order_no',(bid,)).fetchall()
            found=[]
            for cid,number,chapter_title,text in rows:
                for item in occurrences(text):found.append({'chapter_id':cid,'chapter_no':number,**item})
            counts=Counter(x['kind'] for x in found)
            pairs=Counter(f"{x['left']}-{x['right']}" for x in found if x['kind']=='lowercase_syllables')
            capitalized=Counter(f"{x['left']}-{x['right']}" for x in found if x['kind']=='capitalized_or_name')
            result[title]={'book_id':bid,'chapters':len(rows),'total_hyphens':len(found),
                           'counts':dict(counts),'top_lowercase_pairs':pairs.most_common(30),
                           'top_capitalized_pairs':capitalized.most_common(80),
                           'capitalized_examples':[x['sample'] for x in found if x['kind']=='capitalized_or_name'][:25],
                           'foreign_examples':[x['sample'] for x in found if x['kind']=='possible_foreign'][:12],
                           'boundary_examples':[x['sample'] for x in found if x['kind']=='boundary_or_punctuation'][:12]}
    finally:db.close()
    return result

if __name__=='__main__':
    import argparse
    ap=argparse.ArgumentParser();ap.add_argument('--snapshot',type=Path,required=True);ap.add_argument('--output',type=Path,required=True)
    a=ap.parse_args();value=audit(a.snapshot);a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    for title,data in value.items():
        print(title,data['total_hyphens'],data['counts'],'top',data['top_lowercase_pairs'][:10])
