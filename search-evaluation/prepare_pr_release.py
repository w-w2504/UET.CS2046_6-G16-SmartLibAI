"""Create a small, scoreless, checksum-verified PR evaluation bundle."""
from pathlib import Path
from hashlib import sha256
import csv,json,shutil

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'release'
if OUT.exists():raise FileExistsError('PR release already exists; inspect before replacing')
OUT.mkdir()
inputs={
 'dev_final_labels.json':ROOT/'local-output/dev-001/dev_final_labels.json',
 'dev_annotation_pool.tsv':ROOT/'local-output/dev-001/dev_annotation_primary.tsv',
 'dev_pool.sha256':ROOT/'local-output/dev-001/dev_pool.sha256',
 'dev_baseline_metrics.json':ROOT/'local-output/dev-001/dev_baseline_provisional.json',
 'dev_rrf_grid.json':ROOT/'local-output/dev-001/dev_rrf_grid.json',
 'test_final_labels.json':ROOT/'local-output/test-001/test_final_labels.json',
 'test_annotation_pool.tsv':ROOT/'local-output/test-001/test_annotation_primary.tsv',
 'test_pool.sha256':ROOT/'local-output/test-001/test_pool.sha256',
 'test_final_metrics.json':ROOT/'local-output/test-001/test_final_metrics.json',
 'test_lock.json':ROOT/'local-output/test-001/test_lock.json',
 'test_final_labels_manifest.json':ROOT/'local-output/test-001/test_final_labels_manifest.json',
 'test_ai_proposals_full.tsv':ROOT/'local-output/test-001/test_ai_proposals_full.tsv',
 'test_ai_provisional_metrics.json':ROOT/'local-output/test-001/test_ai_provisional_metrics.json',
}
def digest(p):return sha256(p.read_bytes()).hexdigest()
records={}
for name,src in inputs.items():
    dst=OUT/name;shutil.copyfile(src,dst)
    if digest(src)!=digest(dst):raise ValueError(f'Copy mismatch {name}')
    records[name]={'sha256':digest(dst),'source_sha256':digest(src),'bytes':dst.stat().st_size}
for split in ('dev','test'):
    src=ROOT/f'local-output/{split}-001/{split}_rankings_private.tsv'
    dst=OUT/f'{split}_rankings_scoreless.tsv'
    with src.open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f,delimiter='\t'))
    fields=['query_id','method','rank','book_id']
    if not rows or not all(set(fields)<=set(r) for r in rows):raise ValueError('Rank columns')
    with dst.open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fields,delimiter='\t',lineterminator='\n');w.writeheader();w.writerows({k:r[k] for k in fields} for r in rows)
    records[dst.name]={'sha256':digest(dst),'source_sha256':digest(src),'bytes':dst.stat().st_size,'scores':'removed'}
manifest={'status':'PR_PREPARED_NOT_COMMITTED','develop_base':'origin/develop',
          'source_snapshot_manifest_sha256':'28388dc76381eb60c1c41ec7c6b1adc95df7bdf8e6127418982b31fdeb82c4ba',
          'query_files':['queries_final.tsv','queries_test_v2.tsv'],
          'files':records,
          'privacy':'No scores, original human workbooks, model cache or snapshot payloads in this bundle',
          'provenance_limit':'Adjudicator ID/time not separately verified; DEV primary source workbook hash missing'}
(OUT/'release_manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps({'files':len(records)+1,'bytes':sum(x['bytes'] for x in records.values()),'path':str(OUT)},ensure_ascii=False))
