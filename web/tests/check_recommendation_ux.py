"""C48 browser journeys; reuse C27 fixtures, write private evidence to a new dir.

Requires an explicitly started non-demo Vite/API server. No server shutdown,
uploads, encoder calls or quality evaluation. Viewports are emulation, not devices.
"""
import argparse
import asyncio
import hashlib
import json
import sqlite3
from pathlib import Path
from urllib.parse import quote

import httpx
from playwright.async_api import async_playwright, expect
from check_recommendation_browser import Fixture, state, stored, mock_checks, real_checks


class RecordingBrowser:
    def __init__(self, browser, directory):
        self.browser, self.directory, self.contexts = browser, directory, []
        self.pages = []

    async def new_context(self, **kwargs):
        context = await self.browser.new_context(**kwargs,
            record_video_dir=str(self.directory / 'videos'),
            record_video_size={'width':1280, 'height':900})
        self.contexts.append(context)
        context.on('page', lambda page:self.pages.append((page,kwargs.get('viewport'))))
        return context

    async def close(self):
        for context in self.contexts:
            await context.close()

    async def videos(self):
        return [{'path':str(Path(await page.video.path()).relative_to(self.directory)),
                 'initial_viewport':viewport} for page,viewport in self.pages if page.video]


async def history_check(browser, base, out, width):
    """Synthetic history/temporary-state fixture on both viewports."""
    context = await browser.new_context(viewport={'width':width,'height':900})
    fixture = Fixture()
    await context.route('**/api/v1/**', fixture.respond)
    page = await context.new_page()
    initial = state(['S'], ['R6'])
    long_title = 'Synthetic long title for mobile seed selection '+('long words '*10)
    initial['preference_books']['S']['title'] = fixture.books['S']['title'] = long_title
    await page.add_init_script("if(!sessionStorage.getItem('ai_library_v1'))sessionStorage.setItem('ai_library_v1',"
                              +json.dumps(json.dumps(initial))+")")
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    await page.goto(base+'/recommendations?snapshot_id=ui-v1')
    chip_button=page.locator('.seed-chip button')
    await expect(chip_button).to_be_visible()
    chip_geometry=await chip_button.evaluate('el=>{const r=document.createRange();r.selectNodeContents(el);return {height:el.getBoundingClientRect().height,textLines:r.getClientRects().length}}')
    assert chip_geometry['height']>=44 and chip_geometry['textLines']==1,chip_geometry
    await page.screenshot(path=str(out/f'seed-long-title-{width}.png'),full_page=True)
    if width <= 640:
        await page.get_by_role('button',name='Bộ lọc',exact=True).click()
    await page.get_by_role('checkbox',name='Genre 1',exact=True).check()
    await page.get_by_label('Số kết quả',exact=True).fill('3')
    await page.get_by_role('button',name='Gợi ý cho tôi',exact=True).click()
    await expect(page.locator('.recommendation-card')).to_have_count(3)
    await page.get_by_role('button',name='Ẩn Title R1',exact=True).click()
    await expect(page.get_by_role('heading',name='Title R2',exact=True)).to_be_visible()
    saved = await stored(page)
    await page.get_by_role('heading',name='Title R2',exact=True).get_by_role('link').click()
    await page.go_back()
    await expect(page.get_by_role('heading',name='Gợi ý sách theo sở thích',exact=True)).to_be_visible()
    assert await stored(page) == saved
    await expect(page.locator('.recommendation-card')).to_have_count(0)
    await expect(page.get_by_label('Số kết quả',exact=True)).to_have_value('3')
    assert await page.evaluate("document.activeElement.id") == 'main-content'
    await page.go_forward()
    await expect(page.get_by_role('heading',name='Title R2',exact=True)).to_be_visible()
    await page.get_by_role('button',name='Sách tương tự',exact=True).click()
    await expect(page.locator('.recommendation-card')).to_have_count(5)
    await page.get_by_label('Số kết quả',exact=True).fill('2')
    await page.get_by_role('button',name='Gợi ý cho tôi',exact=True).click()
    await expect(page.locator('.recommendation-card')).to_have_count(2)
    await page.get_by_role('button',name='Ẩn Title R1',exact=True).click()
    await expect(page.get_by_role('heading',name='Title R3',exact=True)).to_be_visible()
    assert await stored(page) == saved  # Similar has its own URL, not another store.
    temporary_url = page.url
    await page.get_by_role('heading',name='Title R3',exact=True).get_by_role('link').click()
    await page.go_back()
    await expect(page.locator('.recommendation-card')).to_have_count(2)
    assert page.url == temporary_url
    assert fixture.calls[-1]['payload']['exclude_book_ids'] == ['R1']
    assert fixture.calls[-1]['payload']['seed_book_ids'] == ['R2']
    assert await stored(page) == saved
    await page.go_forward()
    await expect(page.get_by_role('heading',name='Title R3',exact=True)).to_be_visible()
    await page.go_back()
    await expect(page.locator('.recommendation-card')).to_have_count(2)
    await page.reload()
    await expect(page.locator('.recommendation-card')).to_have_count(2)
    assert page.url == temporary_url and await stored(page) == saved
    assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    await page.evaluate('window.scrollTo(0,0)')
    await page.screenshot(path=str(out/f'mock-history-{width}.png'),full_page=True)
    # A fresh tab without opener starts its own session; no cross-tab persistence promise.
    fresh = await context.new_page()
    await fresh.goto(base+'/recommendations?snapshot_id=ui-v1')
    await expect(fresh.get_by_role('heading',name='Chưa chọn sách',exact=True)).to_be_visible()
    await fresh.close()
    assert not errors, errors
    await context.close()
    return {'width':width,'checks':['saved_filters_hidden_k_back_forward_idle',
        'temporary_similar_hidden_k_back_forward_reload','fresh_tab_without_opener',
        'navigation_focus_and_no_overflow','long_seed_remove_button_one_line'],
        'seed_button':chip_geometry,'page_errors':errors}


async def breakpoints_and_search(browser, base, out):
    context=await browser.new_context(viewport={'width':640,'height':900})
    fixture=Fixture()
    async def route(request):
        if request.request.url.split('?')[0].endswith('/search'):
            await request.fulfill(content_type='application/json',body=json.dumps(dict(
                items=[fixture.books['S']],status='ok',message=None,snapshot_id='ui-v1',request_id='fixture-search')))
        else: await fixture.respond(request)
    await context.route('**/api/v1/**',route)
    page=await context.new_page()
    await page.goto(base+'/?snapshot_id=ui-v1')
    await page.get_by_label('Bạn muốn đọc về điều gì?',exact=True).fill('synthetic need')
    await page.get_by_role('button',name='Tìm sách',exact=True).click()
    await page.get_by_role('heading',name='Title S',exact=True).get_by_role('link').click()
    await page.get_by_role('button',name='Chọn làm sở thích',exact=True).click()
    await page.get_by_role('button',name='Xem gợi ý',exact=True).click()
    await page.get_by_role('button',name='Gợi ý cho tôi',exact=True).click()
    await expect(page.locator('.recommendation-card')).to_have_count(5)
    assert (await stored(page))['seed_book_ids']==['S']
    for width in (640,641,768):
        await page.set_viewport_size({'width':width,'height':900})
        assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        assert await page.locator('.recommend-card-actions button').evaluate_all(
            'els=>els.every(el=>el.getBoundingClientRect().height>=44 && el.getBoundingClientRect().width>=120)')
        await page.evaluate('window.scrollTo(0,0)')
        await page.screenshot(path=str(out/f'breakpoint-{width}.png'),full_page=True)
    await context.close()
    return {'checks':['search_detail_select_recommend_fixture','layout_640_641_768'],
            'widths':[640,641,768]}


async def mobile_real(browser, base, out, directory):
    """Full mobile path, separately from C27's desktop path/mobile result check."""
    sid=directory.name
    async with httpx.AsyncClient(base_url=base,trust_env=False,timeout=20) as http:
        listing=(await http.get('/api/v1/books',params={'snapshot_id':sid,'limit':20})).json()
        choices=[]
        for b in listing['items']:
            if any(v['work_id']==b['work_id'] for v in choices): continue
            r=await http.post('/api/v1/recommend',json={'seed_book_ids':[b['book_id']],'snapshot_id':sid})
            if r.status_code==200: choices.append(b)
            if len(choices)==3: break
    assert len(choices)==3
    context=await browser.new_context(viewport={'width':390,'height':844})
    page=await context.new_page()
    errors=[]
    page.on('pageerror',lambda error: errors.append(str(error)))
    responses=[]
    async def send(button):
        async with page.expect_response(lambda r:r.request.method=='POST' and r.url.split('?')[0].endswith('/recommend')) as response:
            await button.click()
        reply=await response.value
        data=await reply.json()
        assert reply.status==200 and data['snapshot_id']==sid
        await expect(page.locator('.recommendation-card')).to_have_count(len(data['items']))
        assert await page.locator('.recommendation-card h2').all_text_contents()==[b['title'] for b in data['items']]
        assert len({b['work_id'] for b in data['items']})==len(data['items'])
        responses.append(data)
        return data
    await page.goto(base+'/?snapshot_id='+sid)
    await page.get_by_role('heading',name=choices[0]['title'],exact=True).get_by_role('link').click()
    for i,book in enumerate(choices):
        if i: await page.goto(base+'/books/'+quote(book['book_id'])+'?snapshot_id='+sid)
        await page.get_by_role('button',name='Chọn làm sở thích',exact=True).click()
        await page.get_by_role('button',name='Xem gợi ý',exact=True).click()
        data=await send(page.get_by_role('button',name='Gợi ý cho tôi',exact=True))
        assert not {b['work_id'] for b in data['items']} & {b['work_id'] for b in choices[:i+1]}
    await page.screenshot(path=str(out/'mobile-selected-result.png'),full_page=True)
    hidden=data['items'][0]
    data=await send(page.get_by_role('button',name='Ẩn '+hidden['title'],exact=True))
    assert hidden['work_id'] not in {b['work_id'] for b in data['items']}
    await page.screenshot(path=str(out/'mobile-hidden-refreshed.png'),full_page=True)
    saved=await stored(page)
    title=data['items'][0]['title']
    await page.get_by_role('heading',name=title,exact=True).get_by_role('link').click()
    await page.go_back()
    await expect(page.get_by_role('heading',name='Gợi ý sách theo sở thích',exact=True)).to_be_visible()
    assert await stored(page)==saved
    await expect(page.locator('.recommendation-card')).to_have_count(0)
    await page.go_forward()
    await expect(page.get_by_role('heading',name=title,exact=True)).to_be_visible()
    await page.go_back()
    await expect(page.get_by_role('heading',name='Gợi ý sách theo sở thích',exact=True)).to_be_visible()
    await page.screenshot(path=str(out/'mobile-back-forward-preserved.png'),full_page=True)
    await send(page.get_by_role('button',name='Gợi ý cho tôi',exact=True))
    async def offline(route): await route.abort('internetdisconnected')
    await page.route('**/api/v1/recommend',offline,times=1)
    title=responses[-1]['items'][0]['title']
    await page.get_by_role('button',name='Ẩn '+title,exact=True).click()
    await expect(page.get_by_role('button',name='Thử lại',exact=True)).to_be_visible()
    after_failure=await stored(page)
    assert after_failure['seed_book_ids']==saved['seed_book_ids'] and len(after_failure['exclude_book_ids'])==2
    await page.screenshot(path=str(out/'mobile-network-error-keeps-state.png'),full_page=True)
    await send(page.get_by_role('button',name='Thử lại',exact=True))
    assert await stored(page)==after_failure
    assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    assert not errors, errors
    with sqlite3.connect((directory/'catalog.sqlite').as_uri()+'?mode=ro&immutable=1',uri=True) as conn:
        pending=conn.execute("SELECT b.book_id FROM books b WHERE b.snapshot_id=? AND (SELECT count(DISTINCT s.content_type) FROM sources s WHERE s.snapshot_id=b.snapshot_id AND s.book_id=b.book_id AND s.content_type IN ('metadata','summary') AND s.rights_status='approved')<2 ORDER BY b.book_id",(sid,)).fetchall()
    assert pending, 'Real pending-seed check requires a pending book; report missing coverage explicitly'
    async with page.expect_response(lambda r:'/similar' in r.url) as response:
        await page.goto(base+'/recommendations?similar='+quote(pending[0][0])+'&snapshot_id='+sid)
    reply=await response.value
    detail=await reply.json()
    assert reply.status==422 and detail['code']=='invalid_input' and detail['field']=='id'
    await expect(page.get_by_role('button',name='Thử lại',exact=True)).to_be_visible()
    assert await stored(page)==after_failure
    await page.evaluate('window.scrollTo(0,0)')
    await page.screenshot(path=str(out/'mobile-pending-similar-422.png'),full_page=True)
    (out/'mobile-responses.json').write_text(json.dumps(responses,ensure_ascii=False,indent=2),encoding='utf-8')
    await context.close()
    return {'viewport':{'width':390,'height':844},'checks':['real_mobile_1_2_3_seed',
        'real_mobile_hide_work','real_mobile_detail_back_forward','injected_network_retry_real_API',
        'real_pending_similar_422_preserves_preferences'],
        'page_errors':errors}


async def main(args):
    out=Path(args.output_dir).resolve();out.mkdir(parents=True,exist_ok=False)
    directory=Path(args.snapshot_dir).resolve()
    source_files=[directory/n for n in ('catalog.sqlite','books.faiss','mapping.jsonl','manifest.json')]
    hashes=lambda:{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in source_files}
    before=hashes()
    report={'status':'running','viewport_emulation':True,'source_hashes_before':before,
            'base_url':args.base_url,'fixture':[],'real':[]}
    async with async_playwright() as pw:
        native=await pw.chromium.launch(channel='msedge',headless=True)
        browser=RecordingBrowser(native,out)
        report['browser']=native.version
        try:
            async with httpx.AsyncClient(base_url=args.base_url,trust_env=False,timeout=30) as http:
                health=(await http.get('/api/v1/health')).json()
            assert health['recommend_ready'] and health['snapshot_id']==directory.name
            report['health']=health
            for width in (390,1280):
                report['fixture'].append(await history_check(browser,args.base_url,out,width))
                print('PASS history',width,flush=True)
            report['fixture'].append(await breakpoints_and_search(browser,args.base_url,out))
            report['c27_mock_regression']=await mock_checks(browser,args.base_url,out)
            print('PASS C27 mock',len(report['c27_mock_regression']),flush=True)
            report['real'].append(await real_checks(browser,args.base_url,out,directory))
            print('PASS C27 real',flush=True)
            report['real'].append(await mobile_real(browser,args.base_url,out,directory))
            report['status']='passed'
        except Exception as exc:
            report['status']='failed';report['failure']=str(exc)
            for i,context in enumerate(browser.contexts):
                for j,page in enumerate(context.pages):
                    if not page.is_closed(): await page.screenshot(path=str(out/f'failure-{i}-{j}.png'),full_page=True)
            raise
        finally:
            await browser.close();await native.close()
            report['videos']=await browser.videos()
            report['source_hashes_after']=hashes()
            report['source_unchanged']=before==report['source_hashes_after']
            (out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    assert report['source_unchanged']
    print(json.dumps({'status':report['status'],'browser':report['browser'],'report':str(out/'report.json')}))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url',default='http://127.0.0.1:3000')
    parser.add_argument('--output-dir',required=True)
    parser.add_argument('--snapshot-dir',required=True)
    asyncio.run(main(parser.parse_args()))
