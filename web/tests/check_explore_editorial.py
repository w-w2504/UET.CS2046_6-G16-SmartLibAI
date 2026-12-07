"""Explore UI integration: 306 synthetic books, URL history, storage and responsive layouts.

Run against local Vite: python web/tests/check_explore_editorial.py --base-url http://127.0.0.1:3103
No real API or RAG endpoints are called.
"""
import argparse
import io
import json
import re
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from PIL import Image
from playwright.sync_api import expect, sync_playwright

SID = 'explore-test-v1'
BOOKS = [dict(book_id=f'B_explore_{i:03}', work_id=f'W_explore_{i:03}',
    title=f'Những trang sách {i:03}', authors=[['Nguyễn Hiến Lê', 'Thạch Lam', 'Tô Hoài'][i % 3]],
    genres=[['literature', 'psychology', 'history'][i % 3]],
    summary='Mỗi trang sách mở ra một góc nhìn mới về cuộc sống, con người và thế giới quanh ta.',
    cover_url='/covers/test-cover.webp' if i == 0 else '/covers/missing-cover.webp' if i == 1 else None,
    has_fulltext=i == 0) for i in range(306)]
BOOKS[0]['title'] = '10 câu chuyện văn chương'
BOOKS[1]['title'] = 'Đêm trắng'
BOOKS[2]['title'] = 'Dế Mèn phiêu lưu ký'
BOOKS[3]['title'] = '33 câu chuyện với các bà mẹ'
BOOKS[4]['title'] = 'Vang bóng một thời'
BOOKS[301]['title'] = 'Đời viết văn'
GENRES = [dict(code=code, label=label) for code, label in [('literature', 'Văn học'), ('psychology', 'Tâm lý - Kỹ năng'), ('history', 'Lịch sử')]]


def install_api(page, *, mismatch=False, dated=False, new_snapshot=None):
    calls = []
    mode = dict(mismatch=mismatch, topic_failure=False, similar_failure=False, similar_mismatch=False, search_calls=[])

    def handle(route):
        parsed = urlsplit(route.request.url)
        path = parsed.path.removeprefix('/api/v1')
        params = parse_qs(parsed.query)
        calls.append((path, params))
        snapshot = params.get('snapshot_id', [SID])[0]
        envelope = dict(snapshot_id=snapshot, request_id='explore-test')
        if path == '/health':
            data = dict(envelope, snapshot_id=new_snapshot or SID, catalog_ready=True, search_ready=True,
                        recommend_ready=True, rag_ready=False)
        elif path == '/search':
            payload = route.request.post_data_json
            mode['search_calls'].append(payload)
            assert route.request.method == 'POST' and payload['snapshot_id'] in (SID, new_snapshot)
            envelope['snapshot_id'] = payload['snapshot_id']
            q = payload['q'].casefold()
            rows = [BOOKS[301]] if q == 'doi viet van' else [BOOKS[20]] if q == '020' else [BOOKS[0]] if q == '10' else []
            selected = payload.get('filters') or {}
            rows = [book for book in rows if (not selected.get('authors') or set(book['authors']) & set(selected['authors']))
                    and (not selected.get('genres') or set(book['genres']) & set(selected['genres']))
                    and (not selected.get('has_fulltext') or book['has_fulltext'])]
            data = dict(envelope, status='ok' if rows else 'no_candidates',
                        message=None if rows else 'Không có sách thỏa bộ lọc',
                        items=[dict(book, rank=i) for i, book in enumerate(rows, 1)])
        elif path == '/books':
            assert snapshot in (SID, new_snapshot)
            assert params.get('limit') == ['20']
            offset = int(params['offset'][0])
            if mode['mismatch']:
                envelope['snapshot_id'] = 'other-version'
            rows = [dict(b, updated_at='2026-12-01T00:00:00Z') if dated and b['book_id'] == 'B_explore_305' else b for b in BOOKS]
            if snapshot == new_snapshot:
                rows = [book for book in rows if book['book_id'] != BOOKS[1]['book_id']]
            data = dict(envelope, items=rows[offset:offset + 20], offset=offset, limit=20, total=len(rows))
        elif path == '/facets':
            data = dict(envelope, genres=GENRES, topics=[dict(code='growth', label='Phát triển bản thân')], authors=[])
        elif path.endswith('/similar'):
            assert params.get('snapshot_id') == [SID]
            assert params.get('k') == ['6']
            assert route.request.method == 'GET'
            if mode['similar_failure']:
                route.fulfill(status=503, json=dict(code='unavailable', message='Service unavailable'))
                return
            source_id = path.split('/')[2]
            rows = [b for b in BOOKS if b['book_id'] != source_id]
            if params.get('has_fulltext') == ['true']:
                rows = [b for b in rows if b['has_fulltext']]
            rows = rows[:6]
            if mode['similar_mismatch']:
                envelope['snapshot_id'] = 'wrong-snapshot'
            data = dict(envelope, status='ok' if rows else 'no_candidates', message=None,
                items=[dict(book, rank=i, reason_text='Gợi ý được trả về từ fixture API.', reason_codes=['shared_genre'], evidence_fields=[]) for i, book in enumerate(rows, 1)])
        elif path == '/recommend':
            payload = route.request.post_data_json
            assert payload['snapshot_id'] in (SID, new_snapshot)
            envelope['snapshot_id'] = payload['snapshot_id']
            rows = list(reversed(BOOKS[-6:]))[:payload['k']]
            data = dict(envelope, status='ok', message=None,
                items=[dict(book, rank=i, reason_text='Fixture', reason_codes=['shared_genre'], evidence_fields=[]) for i, book in enumerate(rows, 1)])
        elif path.startswith('/books/'):
            if snapshot == new_snapshot and path.endswith('/' + BOOKS[1]['book_id']):
                route.fulfill(status=404, json=dict(code='resource_not_found', message='Không tìm thấy sách'))
                return
            if mode['topic_failure']:
                route.fulfill(status=503, json=dict(code='unavailable', message='Chủ đề chưa sẵn sàng'))
                return
            book = next(book for book in BOOKS if book['book_id'] == path.rsplit('/', 1)[-1])
            topics = ['growth'] if int(book['book_id'].rsplit('_', 1)[-1]) % 10 == 0 else []
            data = dict(envelope, book=dict(book, topics=topics, sources=[], language='vi', rag_available=False))
        else:
            raise AssertionError(f'Unexpected API call: {path}')
        route.fulfill(json=data)

    cover = io.BytesIO()
    Image.new('RGB', (120, 180), '#B97C61').save(cover, format='WEBP')
    page.route('**/covers/test-cover.webp', lambda route: route.fulfill(body=cover.getvalue(), content_type='image/webp'))
    page.route('**/covers/missing-cover.webp', lambda route: route.fulfill(status=404))
    page.route('**/api/v1/**', handle)
    return calls, mode


def panel(page):
    trigger = page.locator('.explore-filter-trigger')
    if trigger.get_attribute('aria-expanded') != 'true':
        trigger.click()
    return page.get_by_role('region', name='Tùy chọn lọc', exact=True)


def run(browser, base_url, output):
    page = browser.new_page(viewport=dict(width=1440, height=1000), reduced_motion='reduce')
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    calls, mode = install_api(page, mismatch=True)
    page.goto(base_url + '/?snapshot_id=' + SID)
    expect(page.get_by_role('alert')).to_contain_text('khác phiên bản')
    mode['mismatch'] = False
    page.get_by_role('button', name='Thử lại', exact=True).click()
    cards = page.locator('.explore-grid .explore-book-card')
    query = page.locator('#explore-query')
    fulltext = page.locator('.explore-fulltext')
    expect(cards).to_have_count(30)
    expect(page.get_by_role('heading', name='Khám phá thư viện')).to_be_visible()
    expect(page.locator('.explore-description, .explore-eyebrow, .explore-filters, .explore-curated, .explore-reset, .explore-sort')).to_have_count(0)
    expect(page.locator('.explore-header #explore-query')).to_be_visible()
    assert page.locator('.explore-header').evaluate('''el => {
        const logo = el.querySelector('.brand-title').getBoundingClientRect();
        const nav = el.querySelector('nav').getBoundingClientRect();
        const form = el.querySelector('form').getBoundingClientRect();
        return nav.left > logo.right && nav.left - logo.right <= 45 && form.left > nav.right;
    }''')
    expect(cards.first.locator('img')).to_have_attribute('loading', 'lazy')
    expect(cards.first.locator('img')).to_have_attribute('decoding', 'async')
    expect(cards.first.locator('img')).to_have_css('opacity', '1')
    expect(cards.nth(1).locator('.book-cover-typo')).to_be_visible()
    page.screenshot(path=str(output / 'explore-desktop.png'))

    fulltext.click()
    expect(cards).to_have_count(1)
    expect(fulltext).to_have_attribute('aria-pressed', 'true')
    expect(page.locator('.explore-search-suggestions')).to_have_count(0)
    expect(query).not_to_be_focused()
    expect(page.locator('.explore-filter-trigger .explore-filter-badge')).to_have_text('1')
    page.reload()
    expect(cards).to_have_count(1)
    fulltext.click()
    expect(cards).to_have_count(30)
    expect(page.locator('.explore-search-suggestions')).to_have_count(0)
    expect(query).not_to_be_focused()
    print('PASS fulltext: toggle/reload/badge, no reset button or unexpected search focus', flush=True)

    page.keyboard.press('/')
    expect(query).to_be_focused()
    suggestions = page.get_by_role('region', name='Đề xuất tìm kiếm', exact=True)
    for title in ['Tác giả', 'Thể loại', 'Danh mục']:
        expect(suggestions.get_by_role('heading', name=title, exact=True)).to_be_visible()
    query.fill('doi viet van')
    expect(cards).to_have_count(1)
    expect(cards.first.locator('h3')).to_have_text('Đời viết văn')
    page.get_by_role('button', name='Xóa từ khóa', exact=True).click()
    query.fill('nguyen hien le')
    suggestions.get_by_role('button', name='Nguyễn Hiến Lê', exact=True).click()
    expect(query).to_have_value('')
    expect(page.locator('.explore-filter-trigger .explore-filter-badge')).to_have_text('1')
    assert parse_qs(urlsplit(page.url).query)['authors'] == ['Nguyễn Hiến Lê']
    query.fill('doi viet van')
    expect(page.get_by_role('heading', name='Chưa tìm thấy cuốn sách phù hợp')).to_be_visible()
    page.get_by_role('button', name='Xóa từ khóa', exact=True).click()
    filters = panel(page)
    filters.get_by_role('checkbox', name='Thạch Lam', exact=True).check()
    filters.get_by_role('checkbox', name='Lịch sử', exact=True).check()
    expect(page.get_by_role('heading', name='Chưa tìm thấy cuốn sách phù hợp')).to_be_visible()
    filters.get_by_role('checkbox', name='Tô Hoài', exact=True).check()
    expect(cards).to_have_count(30)
    expect(page.locator('.explore-filter-trigger .explore-filter-badge')).to_have_text('4')
    filters.get_by_role('checkbox', name='Nguyễn Hiến Lê', exact=True).uncheck()
    filters.get_by_role('checkbox', name='Thạch Lam', exact=True).uncheck()
    mode['topic_failure'] = True
    filters.get_by_role('checkbox', name='Phát triển bản thân', exact=True).check()
    page.get_by_role('button', name='Đóng bộ lọc', exact=True).click()
    expect(page.get_by_role('alert')).to_contain_text('Chưa tải được chủ đề')
    mode['topic_failure'] = False
    page.get_by_role('button', name='Thử lại', exact=True).click()
    expect(cards).to_have_count(10, timeout=30000)
    query.fill('020')
    expect(cards).to_have_count(1)
    assert '020' in cards.first.locator('h3').inner_text()
    page.reload()
    expect(cards).to_have_count(1)
    expect(page.locator('.explore-filter-trigger .explore-filter-badge')).to_have_text('3')
    assert any(call['q'] == '020' and call['filters']['authors'] == ['Tô Hoài']
               and call['filters']['genres'] == ['history'] for call in mode['search_calls'])
    print('PASS search/filter: Semantic Search POST, supported filters in API, topic postfilter, retry, URL/reload', flush=True)

    page.get_by_role('button', name='Xóa từ khóa', exact=True).click()
    filters = panel(page)
    for name in ['Tô Hoài', 'Lịch sử', 'Phát triển bản thân']:
        filters.get_by_role('checkbox', name=name, exact=True).uncheck()
    page.get_by_role('button', name='Đóng bộ lọc', exact=True).click()
    expect(cards).to_have_count(30)
    page.get_by_role('button', name='Xem thêm', exact=True).click()
    expect(cards).to_have_count(60)
    cards.nth(40).locator('.explore-cover-link').scroll_into_view_if_needed()
    page.wait_for_timeout(200)
    scroll = page.evaluate('scrollY')
    path = page.url
    catalog_calls = len([p for p, _ in calls if p == '/books'])
    cards.nth(40).locator('.explore-cover-link').click()
    expect(page.locator('.detail-back-btn')).to_be_visible()
    page.locator('.detail-back-btn').click()
    expect(cards).to_have_count(60)
    assert page.url == path
    page.wait_for_function('y => Math.abs(scrollY-y) < 3', arg=scroll)
    assert len([p for p, _ in calls if p == '/books']) == catalog_calls
    page.get_by_role('button', name='Danh sách', exact=True).click()
    expect(cards.first.locator('.explore-book-summary')).to_be_visible()
    page.go_back()
    expect(page.locator('.explore-grid')).to_have_class('explore-grid')
    page.go_forward()
    expect(page.locator('.explore-grid')).to_have_class('explore-grid is-list')
    query.fill('khong-co-cuon-sach-nao-xyz')
    expect(page.get_by_role('heading', name='Chưa tìm thấy cuốn sách phù hợp')).to_be_visible()
    page.get_by_role('button', name='Xem toàn bộ sách', exact=True).click()
    expect(cards).to_have_count(30)
    expect(page.locator('.explore-search-suggestions')).to_have_count(0)
    page.get_by_role('button', name='Lưới bìa', exact=True).click()
    print('PASS navigation: 30/60 batches, detail return and scroll, URL history, grid/list, empty state', flush=True)

    for width, columns in [(1920, 6), (1440, 5), (1100, 4), (900, 3), (899, 3), (820, 3), (650, 3), (649, 2), (390, 2), (375, 2), (320, 2)]:
        page.set_viewport_size(dict(width=width, height=900))
        page.evaluate('scrollTo(0,0)')
        assert page.locator('.explore-grid').evaluate("el => getComputedStyle(el).gridTemplateColumns.split(' ').length") == columns
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), f'Explore overflow {width}'
        filters = panel(page)
        bounds = filters.bounding_box()
        assert bounds['x'] >= 0 and bounds['x'] + bounds['width'] <= width + 1, f'Filter overflow {width}: {bounds}'
        if width in [1440, 390]:
            page.screenshot(path=str(output / f'filters-{width}.png'))
        page.get_by_role('button', name='Đóng bộ lọc', exact=True).click()
    assert not errors, errors
    assert not any(path == '/qa' for path, _ in calls)
    assert mode['search_calls']
    page.close()
    print('PASS responsive: header, grid, filter popup at 320–1920px; no JS errors or RAG requests', flush=True)

    detail = browser.new_page(viewport=dict(width=1440, height=1000), reduced_motion='no-preference')
    detail_errors = []
    detail.on('pageerror', lambda error: detail_errors.append(str(error)))
    detail_calls, detail_mode = install_api(detail)
    detail_mode['similar_failure'] = True
    detail.goto(base_url + '/books/B_explore_000?snapshot_id=' + SID)
    expect(detail.get_by_role('heading', name=BOOKS[0]['title'], exact=True)).to_be_visible()
    expect(detail.locator('#similar-books [role="alert"]')).to_be_visible()
    detail_mode['similar_failure'] = False
    detail.locator('#similar-books').get_by_role('button', name='Thử lại', exact=True).click()
    related = detail.locator('.similar-book')
    expect(related).to_have_count(6)
    expect(detail.get_by_role('button', name='Xem gợi ý', exact=True)).to_have_count(0)
    expect(detail.locator('.similar-detail-link, .similar-reason')).to_have_count(0)
    detail.get_by_role('button', name='Sách tương tự', exact=True).click()
    detail.wait_for_function("document.activeElement.id === 'similar-books-title'")
    detail.wait_for_timeout(350)
    detail.screenshot(path=str(output / 'similar-desktop.png'))
    related.first.locator('.similar-save').focus()
    related.first.locator('.similar-save').click()
    expect(related.first.locator('.similar-save')).to_have_attribute('aria-pressed', 'true')
    assert json.loads(detail.evaluate("localStorage.getItem('smartlib_saved_books_v1')")) == ['B_explore_001']
    assert detail.evaluate("localStorage.getItem('smartlib_favorites_v1')") is None
    detail.locator('.similar-fulltext').click()
    expect(detail.locator('#similar-books')).to_contain_text('Chưa có sách tương tự có toàn văn')
    detail.locator('.similar-fulltext').click()
    expect(related).to_have_count(6)
    related.first.locator('h3 a').click()
    expect(detail.get_by_role('heading', name='Đêm trắng', exact=True)).to_be_visible()
    expect(detail.locator('.similar-book')).to_have_count(6)
    detail.go_back()
    expect(related).to_have_count(6)
    for width in [1440, 1024, 820, 390, 320]:
        detail.set_viewport_size(dict(width=width, height=900))
        assert detail.evaluate('document.documentElement.scrollWidth <= innerWidth'), f'Detail overflow {width}'
        detail.locator('#similar-books').scroll_into_view_if_needed()
        if width == 390:
            detail.screenshot(path=str(output / 'similar-mobile.png'))
    assert not detail_errors, detail_errors
    assert all(p not in ['/recommend', '/qa'] for p, _ in detail_calls)
    detail.close()
    print('PASS similar books: API/retry, 6 covers, removed links/reasons, save, fulltext, cache, source focus, navigation, responsive and no preference/RAG writes', flush=True)

    ranked = browser.new_page(viewport=dict(width=1440, height=1000), reduced_motion='no-preference')
    prefs = dict(schema_version=1, snapshot_id=SID, seed_book_ids=['B_explore_000'], exclude_book_ids=[], filters={}, query='',
        list_state=dict(mode='catalog', offset=0, limit=20, scroll_y=0))
    ranked.add_init_script('sessionStorage.setItem("ai_library_v1", %s)' % json.dumps(json.dumps(prefs)))
    install_api(ranked)
    ranked.goto(base_url + '/?snapshot_id=' + SID)
    expect(ranked.locator('.explore-book-card h3').first).to_have_text(BOOKS[305]['title'])
    ranked.get_by_role('link', name='Tủ sách', exact=True).click()
    expect(ranked.locator('.bookshelf-main-nav [aria-current="page"]')).to_have_text('Tủ sách')
    ranked.get_by_role('link', name='Khám phá', exact=True).click()
    expect(ranked.locator('.explore-header #explore-query')).to_be_visible()
    expect(ranked.locator('.explore-book-card')).to_have_count(30)
    ranked.close()
    print('PASS recommendation ordering and live header search after switching Bookshelf/Explore with motion', flush=True)
    check_snapshot_switch(browser, base_url)


def check_snapshot_switch(browser, base_url):
    new_snapshot = 'explore-test-v2'
    switching = browser.new_page(viewport=dict(width=1440, height=1000), reduced_motion='reduce')
    ids = [book['book_id'] for book in BOOKS[:2]]
    saved = {book['book_id']: {key: book[key] for key in ('book_id', 'work_id', 'title')} for book in BOOKS[:2]}
    prefs = dict(schema_version=1, snapshot_id=SID, seed_book_ids=ids[::-1], favorite_book_ids=ids,
                 exclude_book_ids=[], filters={}, query='', preference_books=saved,
                 list_state=dict(mode='catalog', offset=0, limit=20, scroll_y=0))
    switching.add_init_script('sessionStorage.setItem("ai_library_v1", %s)' % json.dumps(json.dumps(prefs)))
    install_api(switching, new_snapshot=new_snapshot)
    switching.goto(base_url + '/?snapshot_id=' + SID + '&q=10&fulltext=1')
    switching.get_by_role('button', name='Tải dữ liệu mới', exact=True).click()
    expect(switching.locator('main')).to_have_attribute('data-snapshot-id', new_snapshot)
    params = parse_qs(urlsplit(switching.url).query)
    assert urlsplit(switching.url).path == '/' and params['q'] == ['10'] and params['fulltext'] == ['1']
    conflicts = switching.get_by_role('region', name='Lựa chọn cần kiểm tra', exact=True)
    expect(conflicts).to_contain_text('ID không có trong bộ dữ liệu mới.')
    stored = switching.evaluate('JSON.parse(sessionStorage.getItem("ai_library_v1"))')
    assert set(stored['favorite_book_ids']) == set(ids)
    conflicts.get_by_role('button', name='Bỏ lựa chọn', exact=True).click()
    expect(conflicts).to_have_count(0)
    stored = switching.evaluate('JSON.parse(sessionStorage.getItem("ai_library_v1"))')
    assert stored['favorite_book_ids'] == [ids[0]]
    switching.close()
    print('PASS snapshot update stays on Explore, retains query/filters and lets the reader resolve preferences', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--base-url', default='http://127.0.0.1:3105')
    parser.add_argument('--output', default=str(Path(tempfile.gettempdir()) / 'smartlib-final-ui'))
    args = parser.parse_args()
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='msedge', headless=True)
        run(browser, args.base_url, output)
        browser.close()
    print(f'Screenshots: {output}')
