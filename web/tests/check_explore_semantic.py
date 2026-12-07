"""Verify Explore semantic search against a running local release and its API."""

import argparse
import json

from playwright.sync_api import expect, sync_playwright


QUERIES = [
    'tôi muốn tìm sách về cha mẹ',
    'những câu chuyện cảm động về tình cảm gia đình',
    'sách giúp tôi vượt qua khó khăn trong cuộc sống',
    'tôi muốn đọc về số phận người phụ nữ trong xã hội xưa',
    'Cha con nghĩa nặng',
    'Nam Cao',
]


def visible_ids(page):
    return page.locator('.explore-book-card').evaluate_all(
        "cards => cards.map(card => decodeURIComponent(new URL(card.querySelector('h3 a').href).pathname.split('/').pop()))"
    )


def wait_for_ids(page, expected):
    page.wait_for_function(
        "ids => JSON.stringify([...document.querySelectorAll('.explore-book-card h3 a')].map(a => "
        "decodeURIComponent(new URL(a.href).pathname.split('/').pop()))) === JSON.stringify(ids)",
        arg=expected, timeout=20000,
    )


def run(base_url, snapshot_id):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(viewport={'width': 1280, 'height': 900}, reduced_motion='reduce')
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(base_url.rstrip('/') + '/?snapshot_id=' + snapshot_id)
            cards = page.locator('.explore-book-card')
            expect(cards).to_have_count(30, timeout=30000)
            query = page.locator('#explore-query')
            samples = []
            for q in QUERIES:
                with page.expect_response(lambda response: response.url.endswith('/api/v1/search')
                                          and response.request.post_data_json['q'] == q, timeout=25000) as response_info:
                    query.fill(q)
                response = response_info.value
                body = response.json()
                request = response.request.post_data_json
                assert request['snapshot_id'] == snapshot_id and request['q'] == q
                assert request['k'] == 20 and response.status == 200
                ids = [item['book_id'] for item in body['items']]
                wait_for_ids(page, ids)
                assert visible_ids(page) == ids
                row = dict(query=q, method=response.request.method, url=response.url,
                           http=response.status, status=body['status'],
                           top5=[item['title'] for item in body['items'][:5]],
                           frontend_top5=visible_ids(page)[:5], order_matches=True)
                samples.append(body['items'][0])
                print(json.dumps(row, ensure_ascii=False), flush=True)

            with page.expect_response(lambda response: response.url.endswith('/api/v1/search')
                                      and response.request.post_data_json['filters'].get('has_fulltext') is True) as response_info:
                page.locator('.explore-fulltext').click()
            response = response_info.value
            assert response.status == 200
            items = response.json()['items']
            assert all(item['has_fulltext'] for item in items)
            wait_for_ids(page, [item['book_id'] for item in items])
            page.get_by_role('button', name='Xóa từ khóa').click()
            expect(cards).to_have_count(10)
            page.locator('.explore-fulltext').click()
            expect(cards).to_have_count(30)
            print('PASS fulltext filter, clear query and catalog restoration', flush=True)

            attempts = []

            def fail_once(route):
                attempts.append(route.request.post_data_json)
                if len(attempts) == 1:
                    route.fulfill(status=503, json=dict(code='service_unavailable',
                        message='Search unavailable for verification', field=None, module='search', request_id='test'))
                else:
                    route.fulfill(json=dict(snapshot_id=snapshot_id, request_id='test', status='ok',
                                            message=None, items=[{**samples[0], 'rank': 1}]))

            page.route('**/api/v1/search', fail_once)
            query.fill('lỗi backend')
            expect(page.get_by_text('Search unavailable for verification')).to_be_visible()
            expect(cards).to_have_count(0)
            page.get_by_role('button', name='Thử lại').click()
            wait_for_ids(page, [samples[0]['book_id']])
            assert len(attempts) == 2 and attempts[0] == attempts[1]
            page.unroute('**/api/v1/search', fail_once)
            print('PASS backend error, no keyword fallback and retry', flush=True)

            page.evaluate('''([slowItem, latestItem, sid]) => {
              const original = window.fetch;
              window.__searchCalls = [];
              window.fetch = (input, options) => {
                const url = typeof input === 'string' ? input : input.url;
                if (!url.includes('/api/v1/search')) return original(input, options);
                const payload = JSON.parse(options.body);
                window.__searchCalls.push(payload.q);
                const item = payload.q === 'slow query' ? slowItem : latestItem;
                const response = () => new Response(JSON.stringify({snapshot_id:sid, request_id:'race-test',
                  status:'ok', message:null, items:[{...item, rank:1}]}),
                  {status:200, headers:{'Content-Type':'application/json'}});
                return payload.q === 'slow query' ? new Promise(resolve => setTimeout(() => resolve(response()), 900))
                  : Promise.resolve(response());
              };
            }''', [samples[0], samples[-1], snapshot_id])
            query.fill('slow query')
            page.wait_for_function("window.__searchCalls.includes('slow query')")
            query.fill('latest query')
            wait_for_ids(page, [samples[-1]['book_id']])
            page.wait_for_timeout(1000)
            assert visible_ids(page) == [samples[-1]['book_id']]
            assert page.evaluate('window.__searchCalls') == ['slow query', 'latest query']
            page.evaluate('''([item, sid]) => {
              const original = window.fetch;
              window.fetch = (input, options) => {
                const url = typeof input === 'string' ? input : input.url;
                if (!url.includes('/api/v1/search')) return original(input, options);
                const q = JSON.parse(options.body).q;
                if (q === 'timeout probe') return new Promise((resolve, reject) =>
                  options.signal.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')), {once:true}));
                if (q !== 'weak probe' && q !== 'none probe') return original(input, options);
                return Promise.resolve(new Response(JSON.stringify({snapshot_id:sid, request_id:'status-test',
                  status:q === 'weak probe' ? 'weak_match' : 'no_candidates',
                  message:q === 'weak probe' ? 'Kết quả có thể chưa sát nhu cầu' : 'Không có sách thỏa bộ lọc',
                  items:q === 'weak probe' ? [{...item, rank:1}] : []}),
                  {status:200, headers:{'Content-Type':'application/json'}}));
              };
            }''', [samples[0], snapshot_id])
            query.fill('weak probe')
            wait_for_ids(page, [samples[0]['book_id']])
            expect(page.get_by_text('Kết quả có thể chưa sát nhu cầu.')).to_be_visible()
            query.fill('none probe')
            expect(page.get_by_role('heading', name='Chưa tìm thấy cuốn sách phù hợp')).to_be_visible()
            expect(cards).to_have_count(0)
            query.fill('timeout probe')
            expect(page.get_by_text('Tìm kiếm mất quá nhiều thời gian. Bạn có thể thử lại.')).to_be_visible(timeout=16000)
            expect(cards).to_have_count(0)
            assert not errors, errors
            print('PASS latest query, weak_match, no_candidates and timeout; no page errors', flush=True)
        finally:
            browser.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--base-url', default='http://127.0.0.1:3014')
    parser.add_argument('--snapshot-id', default='local-rag-scope10-rc1')
    args = parser.parse_args()
    run(args.base_url, args.snapshot_id)
