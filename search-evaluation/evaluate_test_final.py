"""Score frozen TEST from validated final labels and compare prior AI proposals."""
from collections import Counter,defaultdict
from fractions import Fraction
from pathlib import Path
from hashlib import sha256
import csv,json
from evaluation_toolkit import ndcg_at_10,precision_at_5,digest

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'local-output/test-001';HAND=ROOT/'handoff'
METHODS=('bm25','e5','rrf');METRICS=('ndcg_at_10','precision_at_5')
def read(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f,delimiter='\t'))
def write_csv(p,fields,rows):
    with p.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow(fields);w.writerows(rows)
def main():
    lock=json.loads((OUT/'test_lock.json').read_text(encoding='utf-8'))
    final=json.loads((OUT/'test_final_labels.json').read_text(encoding='utf-8'))
    evidence=json.loads((OUT/'test_final_labels_manifest.json').read_text(encoding='utf-8'))
    ai=json.loads((OUT/'test_ai_provisional_metrics.json').read_text(encoding='utf-8'))
    if final['kind']!='test_final_labels' or final['status']!='FINAL_LABELS_WITH_PARTIAL_ADJUDICATION_PROVENANCE':raise ValueError('Unvalidated final labels')
    if final['pool_sha256']!=digest(OUT/'test_annotation_primary.tsv') or final['query_dataset_sha256']!=lock['query_dataset_sha256']:
        raise ValueError('Pool/query lock mismatch')
    if digest(OUT/'test_rankings_private.tsv')!=ai['rankings_sha256']:
        raise ValueError('Private rankings changed')
    queries=[r for r in read(ROOT/'queries_test_v2.tsv') if r['split']=='test']
    forms={r['query_id']:r['form'] for r in queries}
    if len(forms)!=30 or forms.get('S10-TEST-030')!='filtered':raise ValueError('TEST query set changed')
    pool={(r['query_id'],r['book_id']) for r in read(OUT/'test_annotation_primary.tsv')}
    labels=final['labels'];keys=[(r['query_id'],r['book_id']) for r in labels]
    if len(keys)!=889 or len(set(keys))!=889 or set(keys)!=pool:raise ValueError('Final label coverage differs')
    grades=defaultdict(dict)
    for r in labels:
        if type(r['relevance_label']) is not int or r['relevance_label'] not in (0,1,2):raise ValueError('Bad final label')
        grades[r['query_id']][r['book_id']]=r['relevance_label']
    ranks=defaultdict(list)
    for r in read(OUT/'test_rankings_private.tsv'):
        k=(r['query_id'],r['method'])
        if r['query_id'] not in forms or r['method'] not in METHODS:raise ValueError('Unknown ranking')
        ranks[k].append((int(r['rank']),r['book_id']))
    orders={}
    for q in forms:
        for m in METHODS:
            entries=sorted(ranks[q,m]);order=[b for _,b in entries]
            if [n for n,_ in entries]!=list(range(1,len(entries)+1)) or len(set(order))!=len(order) or not set(order)<=set(grades[q]):
                raise ValueError(f'Bad ranks {q}/{m}')
            orders[q,m]=order
        if set(orders[q,'e5'])|set(orders[q,'bm25'])!=set(grades[q]) or set(orders[q,'rrf'])!=set(grades[q]):
            raise ValueError(f'Ranking/pool differ {q}')
        scores=defaultdict(Fraction)
        for method in ('e5','bm25'):
            for rank,b in enumerate(orders[q,method],1):scores[b]+=Fraction(1,2)/(60+rank)
        if sorted(scores,key=lambda b:(-scores[b],b))!=orders[q,'rrf']:
            raise ValueError(f'Locked RRF formula differs {q}')
    per={q:{m:{'ndcg_at_10':ndcg_at_10(orders[q,m],grades[q]),
                 'precision_at_5':precision_at_5(orders[q,m],grades[q])} for m in METHODS} for q in forms}
    macro={m:{metric:sum(per[q][m][metric] for q in forms)/30 for metric in METRICS} for m in METHODS}
    by_form={form:{m:{metric:sum(per[q][m][metric] for q in forms if forms[q]==form)/sum(forms[q]==form for q in forms)
                       for metric in METRICS} for m in METHODS} for form in ('descriptive','short','filtered')}
    def wtl(a,b,k):
        x=[per[q][a][k]-per[q][b][k] for q in forms]
        return {'win':sum(v>1e-12 for v in x),'tie':sum(abs(v)<=1e-12 for v in x),'loss':sum(v< -1e-12 for v in x)}
    compare={f'{a}_vs_{b}':{metric:wtl(a,b,metric) for metric in METRICS} for a,b in (('e5','bm25'),('rrf','bm25'),('rrf','e5'))}
    delta={m:{metric:{'absolute':macro[m][metric]-macro['bm25'][metric],
                      'relative_pct':(macro[m][metric]/macro['bm25'][metric]-1)*100 if macro['bm25'][metric] else None}
               for metric in METRICS} for m in ('e5','rrf')}
    ai_labels={(r['query_id'],r['book_id']):int(r['ai_proposed_label']) for r in read(OUT/'test_ai_proposals_full.tsv')}
    if set(ai_labels)!=pool:raise ValueError('AI comparison pool changed')
    changed=[{'query_id':q,'book_id':b,'ai_label':ai_labels[q,b],'final_label':grades[q][b]} for q,b in sorted(pool) if ai_labels[q,b]!=grades[q][b]]
    final_vs_ai={m:{metric:macro[m][metric]-ai['macro'][m][metric] for metric in METRICS} for m in METHODS}
    zero_candidates=[q for q in forms if not grades[q]]
    zero_relevant=[q for q in forms if not any(v>0 for v in grades[q].values())]
    result={'status':'FINAL_TEST_METRICS_WITH_PARTIAL_ADJUDICATION_PROVENANCE',
      'source_evidence_status':evidence['status'],'lock_sha256':digest(OUT/'test_lock.json'),
      'final_labels_sha256':digest(OUT/'test_final_labels.json'),'rankings_sha256':digest(OUT/'test_rankings_private.tsv'),
      'query_count':30,'pool_pairs':889,'zero_candidate_queries':zero_candidates,'zero_relevant_queries':zero_relevant,
      'macro':macro,'by_form':by_form,'per_query':per,'win_tie_loss':compare,'delta_vs_bm25':delta,
      'ai_comparison':{'changed_pairs':len(changed),'changed_labels':changed,'macro_delta_final_minus_ai':final_vs_ai},
      'quality_gate':{'selected_method':'e5','baseline':'bm25','test_ndcg_noninferior':macro['e5']['ndcg_at_10']+1e-12>=macro['bm25']['ndcg_at_10'],
                      'human_provenance_complete':False}}
    target=OUT/'test_final_metrics.json'
    if target.exists():raise FileExistsError('Final TEST metrics already exist')
    target.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    HAND.mkdir(exist_ok=True)
    write_csv(HAND/'test_final_metrics_summary.csv',['status','method','ndcg_at_10','precision_at_5'],
              [(result['status'],m,macro[m]['ndcg_at_10'],macro[m]['precision_at_5']) for m in METHODS])
    write_csv(HAND/'test_final_metrics_by_query.csv',['query_id','form','method','ndcg_at_10','precision_at_5'],
              [(q,forms[q],m,per[q][m]['ndcg_at_10'],per[q][m]['precision_at_5']) for q in sorted(forms) for m in METHODS])
    write_csv(HAND/'test_final_metrics_by_form.csv',['form','method','ndcg_at_10','precision_at_5'],
              [(form,m,by_form[form][m]['ndcg_at_10'],by_form[form][m]['precision_at_5']) for form in ('descriptive','short','filtered') for m in METHODS])
    write_csv(HAND/'test_final_label_changes_vs_ai.csv',['query_id','book_id','ai_label','final_label'],
              [(r['query_id'],r['book_id'],r['ai_label'],r['final_label']) for r in changed])
    print(json.dumps({'macro':macro,'label_changes_vs_ai':len(changed),'zero_candidates':zero_candidates,
                      'zero_relevant':zero_relevant,'quality_gate':result['quality_gate']},ensure_ascii=False))
if __name__=='__main__':main()
