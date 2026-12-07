"""Validate TEST source workbooks and import unchanged adjudicated labels."""
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from math import ceil
from pathlib import Path
import csv,json
from openpyxl import load_workbook

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'local-output/test-001'
POOL=OUT/'test_annotation_primary.tsv'
SAMPLE=OUT/'test_annotation_independent.tsv'
FINAL=OUT/'test_annotation_adjudicated.xlsx'
PRIMARY=OUT/'test_primary_completed_original.xlsx'
CROSS=OUT/'test_crosscheck_original.xlsx'
PARTIAL=OUT/'test_primary_partial_original.xlsx'
WORK_SCRIPT=OUT/'test_adjudication_work_script_original.mjs'
FIELDS=('query_text','filters_json','title','authors','genres','topics','summary')
def digest(p):return sha256(p.read_bytes()).hexdigest()
def tsv(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f,delimiter='\t'))
def sheet(p):
    w=load_workbook(p,read_only=True,data_only=True)
    try:
        it=iter(w['Annotation'].values);h=next(it)
        if len(h)!=len(set(h)):raise ValueError('duplicate header')
        return [dict(zip(h,r)) for r in it if any(x is not None for x in r)]
    finally:w.close()
def index(rows,name):
    result={}
    for r in rows:
        key=(r.get('query_id'),r.get('book_id'))
        if not all(key) or key in result:raise ValueError(f'{name}: missing/duplicate pair {key}')
        result[key]=r
    return result
def grade(r):
    v=r.get('relevance_label')
    if type(v) is not int or v not in (0,1,2):raise ValueError(f'Invalid official label: {v!r}')
    return v
def same_meta(rows,pool,name):
    for key,r in rows.items():
        for f in FIELDS:
            if str(r.get(f) or '')!=str(pool[key].get(f) or ''):raise ValueError(f'{name}: {f} differs {key}')
def main():
    lock=json.loads((OUT/'test_lock.json').read_text(encoding='utf-8'))
    if digest(ROOT/'queries_test_v2.tsv')!=lock['query_dataset_sha256']:
        raise ValueError('Query lock mismatch')
    if digest(POOL)!=(OUT/'test_pool.sha256').read_text(encoding='utf-8').split()[0]:
        raise ValueError('Pool checksum mismatch')
    expected_hashes={FINAL:'3ad950de91c32eb74b2c32050ad787848d37d42ae866f12e38bf7a52c1fb77a6',
      PRIMARY:'1b387c40ce0fa8d143b71ec2bcf38880ae58585613aec5ef38e59968f4fe4def',
      CROSS:'ba8bcaa3c3d5cf2784d74ee841337e67c60c1683271f756088847a38459f8773',
      PARTIAL:'cb85808a6d04cf00546a92cb8c4f94ad85dfc80da9fba609743a08cf0afa1ca0',
      WORK_SCRIPT:'4e23a875dfd0b2016b06f0f1dee4ace5651ec7d66082333015355ab7948b47be'}
    for path,h in expected_hashes.items():
        if digest(path)!=h:raise ValueError(f'Source checksum mismatch: {path.name}')
    pool=index(tsv(POOL),'pool');sample=index(tsv(SAMPLE),'sample')
    final=index(sheet(FINAL),'final');primary=index(sheet(PRIMARY),'primary')
    cross=index(sheet(CROSS),'crosscheck');partial=index(sheet(PARTIAL),'partial')
    if len(pool)!=889 or len(final)!=889 or len(primary)!=889 or set(final)!=set(pool) or set(primary)!=set(pool):
        raise ValueError('889-pair primary/final coverage mismatch')
    if len(sample)!=187 or len(cross)!=187 or set(cross)!=set(sample) or not set(cross)<=set(pool):
        raise ValueError('187-pair crosscheck differs from frozen sample')
    if set(partial)!=set(pool):raise ValueError('Partial primary workbook pool differs')
    for name,rows in [('final',final),('primary',primary),('cross',cross)]:same_meta(rows,pool,name)
    per_pool=Counter(q for q,_ in pool);per_cross=Counter(q for q,_ in cross)
    if len(per_pool)!=29 or any(per_cross[q]<ceil(.2*n) for q,n in per_pool.items()):
        raise ValueError('Crosscheck <20% for a query with candidates')
    if any(grade(final[k])!=grade(primary[k]) for k in pool):
        raise ValueError('Final labels differ from completed primary; inspect before import')
    for name,rows in [('primary',primary),('final',final),('cross',cross)]:
        for k,r in rows.items():
            grade(r)
            if not str(r.get('annotator_id') or '').strip() or not str(r.get('annotated_at') or '').strip():
                raise ValueError(f'{name}: missing annotator identity/time {k}')
    primary_ids={str(r['annotator_id']).strip() for r in primary.values()}
    cross_ids={str(r['annotator_id']).strip() for r in cross.values()}
    if len(primary_ids)!=1 or len(cross_ids)!=1 or primary_ids==cross_ids:
        raise ValueError('Primary and crosscheck annotators must be internally consistent and independent')
    disagreements=[]
    for k in sorted(cross):
        if primary[k]['annotator_id']==cross[k]['annotator_id']:
            raise ValueError('Non-independent crosscheck')
        a,b=grade(primary[k]),grade(cross[k])
        if a!=b:
            note=str(final[k].get('evidence_note') or '').strip()
            disagreements.append({'query_id':k[0],'book_id':k[1],'title':pool[k]['title'],
              'primary_label':a,'crosscheck_label':b,'final_label':grade(final[k]),
              'decision_note':note,'adjudicator_id':None,'adjudicated_at':None})
    if len(disagreements)!=3 or {x['query_id'] for x in disagreements}!={'S10-TEST-024'}:
        raise ValueError('Three TEST-024 disagreements not matched')
    if any(x['final_label']!=0 or not x['decision_note'] for x in disagreements):
        raise ValueError('Final TEST-024 decisions/notes invalid')
    # The Work script adds three notes and Summary status. It does not provide
    # a separate adjudicator identity or time; preserve that provenance limit.
    output=OUT/'test_final_labels.json';manifest=OUT/'test_final_labels_manifest.json'
    if output.exists() or manifest.exists():raise FileExistsError('Final TEST artifact already exists')
    labels=[{'query_id':q,'book_id':b,'relevance_label':grade(final[q,b])} for q,b in sorted(pool)]
    doc={'kind':'test_final_labels','status':'FINAL_LABELS_WITH_PARTIAL_ADJUDICATION_PROVENANCE',
      'pool_sha256':digest(POOL),'source_workbook_sha256':digest(FINAL),
      'primary_workbook_sha256':digest(PRIMARY),'crosscheck_workbook_sha256':digest(CROSS),
      'query_dataset_sha256':digest(ROOT/'queries_test_v2.tsv'),'query_count':30,
      'candidate_pairs':889,'crosscheck_pairs':187,'disagreement_count':3,
      'labels':labels,'adjudication':disagreements}
    output.write_text(json.dumps(doc,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    manifest_doc={'created_at_utc':datetime.now(timezone.utc).isoformat(),
      'status':'VALID_LABELS; ADJUDICATOR ID/TIME NOT SEPARATELY VERIFIED',
      'files_sha256':{p.name:digest(p) for p in [FINAL,PRIMARY,CROSS,PARTIAL,WORK_SCRIPT,POOL,SAMPLE,OUT/'test_lock.json',output]},
      'labels':dict(Counter(x['relevance_label'] for x in labels)),
      'primary_annotators':dict(Counter(str(x['annotator_id']) for x in primary.values())),
      'primary_annotated_at':dict(Counter(str(x['annotated_at']) for x in primary.values())),
      'crosscheck_annotators':dict(Counter(str(x['annotator_id']) for x in cross.values())),
      'crosscheck_annotated_at':dict(Counter(str(x['annotated_at']) for x in cross.values())),
      'crosscheck_per_query':dict(sorted(per_cross.items())),
      'crosscheck_min_20pct_passed':True,'disagreements':disagreements,
      'limits':['No separate adjudicator_id or adjudicated_at in supplied workbook/script',
                'Crosscheck original is preserved unchanged; three final decisions recorded in evidence_note',
                'Workbook primary identity/time fields observed, authorship not independently authenticated']}
    manifest.write_text(json.dumps(manifest_doc,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'pairs':889,'labels':manifest_doc['labels'],'crosscheck':187,'disagreements':3,
      'status':manifest_doc['status'],'final_sha256':digest(output)},ensure_ascii=False))
if __name__=='__main__':main()
