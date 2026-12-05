"""Frontend visibility regression against a running local app; no snapshot edits."""
import argparse
import hashlib
import json
from pathlib import Path
from playwright.sync_api import expect, sync_playwright

HIDDEN = 'B_37165d46-9270-4848-9ff2-0e683d418e0d'
WORK = 'W_05508dc9-104f-4994-b7c4-ef642356c31e'


def run(base, snapshot, output):
    output.mkdir(parents=True, exist_ok=False)
    results=[]
    def record(name, evidence, mode='real API/browser'):
        results.append({'case':name,'passed':True,'mode':mode,'evidence':evidence})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        context=browser.new_context(viewport={'width':1280,'height':900},reduced_motion='reduce')
        page=context.new_page();errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
        query='?snapshot_id='+snapshot
        detail=context.request.get(base+'/api/v1/books/'+HIDDEN+query)
        assert detail.status==200
        hidden=detail.json()['book'];assert hidden['work_id']==WORK
        record('API remains unchanged', {'hidden_book_detail_http':detail.status,'work_id':WORK})
        page.goto(base+'/'+query)
        expect(page.locator('.explore-book-card')).to_have_count(30,timeout=45000)
        visible_catalog=page.evaluate("""async sid => {
          const {loadExploreCatalog} = await import('/src/services/exploreCatalog.ts');
          const result = await loadExploreCatalog(sid, new AbortController().signal);
          return {total:result.total,ids:result.books.map(book=>book.book_id)};
        }""",snapshot)
        assert visible_catalog['total']==len(visible_catalog['ids'])==305
        assert HIDDEN not in visible_catalog['ids']
        assert page.locator(f'a[href*="{HIDDEN}"]').count()==0
        record('catalog view uses visible total',305)
        for term in [hidden['title'],'mối quan hệ có sự kiểm soát']:
            with page.expect_response(lambda r:r.url.endswith('/api/v1/search') and r.request.post_data_json['q']==term,timeout=30000) as received:
                page.locator('#explore-query').fill(term)
            response=received.value;assert response.status==200
            data=response.json();expected=[r['book_id'] for r in data['items'] if r['book_id']!=HIDDEN and r['work_id']!=WORK]
            page.wait_for_function("ids => JSON.stringify([...document.querySelectorAll('.explore-book-card h3 a')].map(a => decodeURIComponent(new URL(a.href).pathname.split('/').pop()))) === JSON.stringify(ids)",arg=expected,timeout=25000)
            assert page.locator(f'a[href*="{HIDDEN}"]').count()==0
            assert 'Kết quả tìm kiếm không khớp' not in page.locator('body').inner_text()
            record('Explore search '+term,{'raw_count':len(data['items']),'hidden_in_raw':any(r['book_id']==HIDDEN for r in data['items']),'visible_count':len(expected)})
        page.screenshot(path=str(output/'explore-search.png'),full_page=True)
        page.goto(base+'/search'+query)
        page.locator('#search-need').fill(hidden['title'])
        with page.expect_response(lambda r:r.url.endswith('/api/v1/search'),timeout=30000) as received:
            page.locator('#search-need').press('Enter')
        assert received.value.status==200
        expected_search=[r['book_id'] for r in received.value.json()['items'] if r['book_id']!=HIDDEN and r['work_id']!=WORK]
        expect(page.locator('.book-grid .book-card')).to_have_count(len(expected_search),timeout=25000)
        assert page.locator(f'a[href*="{HIDDEN}"]').count()==0
        record('standalone Search hides target',True)

        for route in ['/books/'+HIDDEN,'/read/'+HIDDEN,'/read/'+HIDDEN+'/ANY_CHAPTER']:
            requests=[]
            listener=lambda req:requests.append(req.url)
            page.on('request',listener)
            page.goto(base+route+query)
            expect(page.get_by_role('heading',name='Sách không khả dụng trên bản demo này.')).to_be_visible()
            assert hidden['title'] not in page.locator('body').inner_text()
            assert not any('/api/v1/books/'+HIDDEN in url or '/api/v1/chapters/' in url for url in requests)
            page.remove_listener('request',listener)
            record('direct route '+route,{'target_data_requests':0})
        page.screenshot(path=str(output/'blocked-route.png'),full_page=True)

        visible=context.request.get(base+'/api/v1/books/SLB_B0018'+query).json()['book']
        state={'schema_version':1,'snapshot_id':snapshot,'favorite_book_ids':[visible['book_id'],HIDDEN],
            'seed_book_ids':[HIDDEN,visible['book_id']],'exclude_book_ids':[],'filters':{},'query':'',
            'preference_books':{b['book_id']:{k:b[k] for k in ['book_id','work_id','title']} for b in [hidden,visible]},
            'list_state':{'mode':'catalog','offset':0,'limit':20,'scroll_y':0}}
        page.evaluate("([state,id]) => {sessionStorage.setItem('ai_library_v1',JSON.stringify(state));localStorage.setItem('smartlib_favorites_v1',JSON.stringify(state));localStorage.setItem('smartlib_saved_books_v1',JSON.stringify([id,'SLB_B0018']));localStorage.setItem('smartlib_reading_history_v1',JSON.stringify([{bookId:id,chapterId:'OLD',chapterTitle:'Old history'}]));}",[state,HIDDEN])
        page.goto(base+'/library'+query)
        expect(page.locator('.bookshelf-book')).to_have_count(2,timeout=25000)
        assert hidden['title'] not in page.locator('body').inner_text()
        assert page.locator(f'a[href*="{HIDDEN}"]').count()==0
        record('stored favorites/saved/history are hidden',{'visible_rows':2,'original_storage_retained':page.evaluate("id => JSON.parse(localStorage.getItem('smartlib_saved_books_v1')).includes(id)",HIDDEN)})

        edition='VISIBILITY_OTHER_EDITION'
        edition_pattern='**/api/v1/books/'+edition+'?*'
        edition_detail={**detail.json(),'book':{**hidden,'book_id':edition}}
        page.route(edition_pattern,lambda route:route.fulfill(status=200,content_type='application/json',body=json.dumps(edition_detail)))
        page.evaluate("""([state,id]) => {
          const empty={...state,favorite_book_ids:[],seed_book_ids:[],preference_books:{}};
          sessionStorage.setItem('ai_library_v1',JSON.stringify(empty));
          localStorage.setItem('smartlib_favorites_v1',JSON.stringify(empty));
          localStorage.setItem('smartlib_saved_books_v1',JSON.stringify([id]));
          localStorage.setItem('smartlib_reading_history_v1','[]');
        }""",[state,edition])
        page.goto(base+'/library'+query)
        expect(page.locator('#shelf-saved .bookshelf-empty')).to_be_visible(timeout=25000)
        expect(page.locator('#shelf-saved .bookshelf-book')).to_have_count(0)
        assert page.evaluate("id => JSON.parse(localStorage.getItem('smartlib_saved_books_v1')).includes(id)",edition)
        record('new hidden edition leaves a proper empty shelf',{'visible_rows':0,'stored_record_retained':True},'browser with deliberate mock edition detail')
        page.unroute(edition_pattern)

        seed='SLB_B0001'
        raw=context.request.get(base+f'/api/v1/books/{seed}/similar{query}&k=6').json()
        allowed=[r for r in raw['items'] if r['work_id']!=WORK][:2];assert len(allowed)==2
        # Force a high-ranked hidden candidate to prove the actual shelf filters.
        hidden_hit={**allowed[0],**{k:hidden[k] for k in ['book_id','work_id','title','authors','genres','has_fulltext']},'rank':1}
        payload={**raw,'status':'ok','message':None,'items':[hidden_hit]+[{**r,'rank':i+2} for i,r in enumerate(allowed)]}
        def similar_response(route):route.fulfill(status=200,content_type='application/json',body=json.dumps(payload))
        pattern='**/api/v1/books/'+seed+'/similar?*'
        page.route(pattern,similar_response)
        page.goto(base+'/books/'+seed+query)
        expect(page.locator('.similar-book')).to_have_count(2,timeout=30000)
        assert page.locator(f'a[href*="{HIDDEN}"]').count()==0
        record('Similar shelf removes high-ranked hidden candidate',{'raw_items':3,'visible_items':2},'browser with deliberate mock Similar response; real catalog/detail')
        payload['items']=[hidden_hit]
        page.reload()
        expect(page.locator('.similar-message')).to_contain_text('Chưa có sách tương tự',timeout=25000)
        record('Similar empty after display filtering',True,'browser with deliberate mock Similar response')
        page.unroute(pattern,similar_response)
        page.set_viewport_size({'width':390,'height':844})
        page.goto(base+'/books/'+HIDDEN+query)
        expect(page.get_by_role('heading',name='Sách không khả dụng trên bản demo này.')).to_be_visible()
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.screenshot(path=str(output/'blocked-mobile.png'),full_page=True)
        record('mobile blocked page does not overflow',390)
        assert not errors,errors
        record('uncaught browser errors',0)
        context.close();browser.close()
    report={'snapshot':snapshot,'base_url':base,'passed':len(results),'failed':0,'cases':results}
    (output/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--base-url',default='http://127.0.0.1:3046');parser.add_argument('--snapshot',default='local-rag-scope10-rc1');parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();run(args.base_url.rstrip('/'),args.snapshot,args.output)
