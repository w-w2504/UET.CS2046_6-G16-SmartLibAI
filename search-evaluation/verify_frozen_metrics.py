"""Read-only recomputation of the saved DEV and TEST macro metrics."""
from collections import defaultdict
from fractions import Fraction
from pathlib import Path
import csv,json
import argparse
from evaluation_toolkit import ndcg_at_10,precision_at_5,digest

ROOT=Path(__file__).resolve().parent
def read(path):
    with path.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f,delimiter='\t'))
def check(split,release=False):
    base=ROOT/'release' if release else ROOT/f'local-output/{split}-001'
    if split=='dev':
        labels_path=base/'dev_final_labels.json'
        ranks_path=base/('dev_rankings_scoreless.tsv' if release else 'dev_rankings_private.tsv')
        saved=json.loads((base/('dev_baseline_metrics.json' if release else 'dev_baseline_provisional.json')).read_text(encoding='utf-8'))['metrics']['macro']
        query_path=ROOT/'queries_final.tsv'
    else:
        labels_path=base/'test_final_labels.json'
        ranks_path=base/('test_rankings_scoreless.tsv' if release else 'test_rankings_private.tsv')
        saved=json.loads((base/'test_final_metrics.json').read_text(encoding='utf-8'))['macro']
        query_path=ROOT/'queries_test_v2.tsv'
        lock=json.loads((base/'test_lock.json').read_text(encoding='utf-8'))
        assert digest(query_path)==lock['query_dataset_sha256']
    labels=json.loads(labels_path.read_text(encoding='utf-8'))['labels']
    if release:
        manifest=json.loads((base/'release_manifest.json').read_text(encoding='utf-8'))
        for name,info in manifest['files'].items():
            assert digest(base/name)==info['sha256']
        pool=read(base/f'{split}_annotation_pool.tsv')
        pool_keys={(r['query_id'],r['book_id']) for r in pool}
        assert len(pool_keys)==len(pool)==len(labels)
        assert digest(base/f'{split}_annotation_pool.tsv')==(base/f'{split}_pool.sha256').read_text(encoding='utf-8').split()[0]
        assert pool_keys=={(r['query_id'],r['book_id']) for r in labels}
    grades=defaultdict(dict)
    for row in labels:
        q,b=row['query_id'],row['book_id']
        assert b not in grades[q] and row['relevance_label'] in (0,1,2)
        grades[q][b]=row['relevance_label']
    query_ids=[r['query_id'] for r in read(query_path) if r['split']==split]
    assert len(query_ids)==(20 if split=='dev' else 30)
    ranks=defaultdict(list)
    for row in read(ranks_path):ranks[row['query_id'],row['method']].append((int(row['rank']),row['book_id']))
    macro={}
    for method in ('bm25','e5','rrf'):
        values=[]
        for q in query_ids:
            order=[b for _,b in sorted(ranks[q,method])]
            assert len(order)==len(set(order)) and set(order)<=set(grades[q])
            values.append((ndcg_at_10(order,grades[q]),precision_at_5(order,grades[q])))
        macro[method]={'ndcg_at_10':sum(v[0] for v in values)/len(values),
                       'precision_at_5':sum(v[1] for v in values)/len(values)}
        for metric in macro[method]:assert abs(macro[method][metric]-saved[method][metric])<1e-12
    if split=='test':
        assert not grades['S10-TEST-030'] and not any(ranks['S10-TEST-030',m] for m in ('bm25','e5','rrf'))
        for q in query_ids:
            score=defaultdict(Fraction)
            for method in ('e5','bm25'):
                for rank,b in sorted(ranks[q,method]):score[b]+=Fraction(1,2)/(60+rank)
            assert sorted(score,key=lambda b:(-score[b],b))==[b for _,b in sorted(ranks[q,'rrf'])]
    return macro
def main():
    parser=argparse.ArgumentParser();parser.add_argument('--release',action='store_true');args=parser.parse_args()
    print(json.dumps({'DEV':check('dev',args.release),'TEST':check('test',args.release)},ensure_ascii=False))
if __name__=='__main__':
    main()
