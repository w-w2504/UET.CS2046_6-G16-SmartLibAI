"""Check frozen TEST retrieval and blind workbooks without assigning labels."""
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
import csv
import json
from openpyxl import load_workbook

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'local-output/test-001'
def rows(name):
    with (OUT/name).open(encoding='utf-8',newline='') as f:return list(csv.DictReader(f,delimiter='\t'))
def digest(path):return sha256(path.read_bytes()).hexdigest()
def main():
    lock=json.loads((OUT/'test_lock.json').read_text(encoding='utf-8'))
    assert digest(ROOT/'queries_test_v2.tsv')==lock['query_dataset_sha256']
    assert digest(Path('D:/UET.CS2046_6-G16-SmartLibAI/data/snapshots/local-rag-scope10-rc1/manifest.json'))==lock['snapshot_manifest_sha256']
    p=rows('test_annotation_primary.tsv');s=rows('test_annotation_independent.tsv');r=rows('test_rankings_private.tsv')
    assert len(p)==889 and len(s)==187
    pairs={(x['query_id'],x['book_id']) for x in p}
    assert len(pairs)==len(p)
    assert {(x['query_id'],x['book_id']) for x in s} <= pairs
    assert all(not x['relevance_label'] and not x['annotator_id'] and not x['annotated_at'] for x in p+s)
    methods=defaultdict(set);counts=Counter(x['query_id'] for x in p);scounts=Counter(x['query_id'] for x in s)
    for x in r:methods[(x['query_id'],x['method'])].add(x['book_id'])
    for q,n in counts.items():
        assert methods[q,'e5']|methods[q,'bm25']=={b for q2,b in pairs if q2==q}
        assert methods[q,'rrf']==methods[q,'e5']|methods[q,'bm25']
        assert scounts[q] >= (n+4)//5
    assert not counts['S10-TEST-030'] and len(counts)==29
    for file,tsv in [('test_annotation_primary.xlsx',p),('test_annotation_independent.xlsx',s)]:
        wb=load_workbook(OUT/file,read_only=True,data_only=True)
        ws=wb['Annotation']
        rows_excel=list(ws.values)
        header=rows_excel[0]
        assert len(rows_excel)-1==len(tsv)
        assert not {'method','rank','score'} & set(header)
        for vals,src in zip(rows_excel[1:],tsv):
            row=dict(zip(header,vals))
            assert row['query_id']==src['query_id'] and row['book_id']==src['book_id']
            assert row['title']==src['title'] and row['summary']==src['summary']
            assert row['relevance_label'] is None
        wb.close()
    assert (OUT/'test_pool.sha256').read_text(encoding='utf-8').split()[0]==digest(OUT/'test_annotation_primary.tsv')
    print(json.dumps({'query_count':30,'nonempty_queries':29,'no_candidates':['S10-TEST-030'],'pool_pairs':len(p),'crosscheck_pairs':len(s),'per_nonempty_query_crosscheck_minimum':True,'blind_workbooks':'PASS','checksum':'PASS'}))
if __name__=='__main__':main()
