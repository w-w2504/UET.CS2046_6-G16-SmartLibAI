"""Bookshelf integration checks using synthetic API/storage fixtures."""
import argparse
import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from playwright.sync_api import expect, sync_playwright
from check_reader_design import PARAGRAPHS

SNAPSHOT = 'shelf-test-v1'
TITLES = ['Những ngày thơ ấu', 'Đêm trắng', 'Dế Mèn phiêu lưu ký', 'Sống mòn', 'Hai đứa trẻ', 'Vang bóng một thời']
BOOKS = [dict(book_id=f'B_shelf_{i + 1}', work_id=f'W_shelf_{i + 1}', title=title,
    authors=[['Nguyên Hồng', 'Fyodor Dostoevsky', 'Tô Hoài', 'Nam Cao', 'Thạch Lam', 'Nguyễn Tuân'][i]],
    cover_url=None, summary='Văn bản giả lập để kiểm tra giao diện.', genres=[], topics=[], sources=[], has_fulltext=True)
    for i, title in enumerate(TITLES)]


def seed(page, *, empty=False, retired=False):
    data = {} if empty else {
        'smartlib_saved_books_v1': [book['book_id'] for book in BOOKS[:5]],
        'smartlib_reading_history_v1': [dict(bookId=book['book_id'], chapterId=f'H_shelf_{i + 1}_1', chapterTitle='Chương 1: Mở trang sách') for i, book in enumerate(BOOKS[:3])],
        'smartlib_favorites_v1': dict(snapshot_id=SNAPSHOT, favorite_book_ids=[book['book_id'] for book in BOOKS[:5]],
            preference_books={book['book_id']: {key: book[key] for key in ['book_id', 'work_id', 'title']} for book in BOOKS[:5]}, preference_conflicts={}),
        'smartlib_reading_positions_v1': [dict(bookId=book['book_id'], chapterId=f'H_shelf_{i + 1}_1',
            snapshotId='shelf-retired-v1' if retired and i == 0 else SNAPSHOT, chapterNumber=1, chapterCount=3,
            pageNumber=3 if i == 0 else 1, pageCount=23, fontSize=18, desktop=True, viewportWidth=744, viewportHeight=686)
            for i, book in enumerate(BOOKS[:3])],
    }
    page.add_init_script('''(() => {
        if (sessionStorage.getItem('bookshelf-test-seeded')) return;
        const data = %s;
        localStorage.clear(); sessionStorage.clear();
        for (const [key, value] of Object.entries(data)) localStorage.setItem(key, JSON.stringify(value));
        sessionStorage.setItem('bookshelf-test-seeded', '1');
    })()''' % json.dumps(data))


def install_api(page, failed=None):
    requests = []
    def handle(route):
        parsed = urlparse(route.request.url)
        path = parsed.path
        snapshot = parse_qs(parsed.query).get('snapshot_id', [SNAPSHOT])[0]
        requests.append((path, snapshot))
        envelope = dict(snapshot_id=snapshot, request_id='bookshelf-test')
        if snapshot == 'shelf-retired-v1' or failed and path.endswith(f'/books/{failed}'):
            route.fulfill(status=404, json=dict(message='Phiên bản sách không còn được phục vụ', code='resource_not_found'))
            return
        if path.endswith('/health'):
            data = dict(envelope, catalog_ready=True, search_ready=True, recommend_ready=True, rag_ready=False)
        elif path.endswith('/similar'):
            data = dict(envelope, status='no_candidates', items=[], message=None)
        elif '/books/' in path:
            book_id = path.split('/books/')[1].split('/')[0]
            book = next(book for book in BOOKS if book['book_id'] == book_id)
            number = int(book_id.rsplit('_', 1)[1])
            if path.endswith('/chapters'):
                data = dict(envelope, book_id=book_id, items=[dict(book_id=book_id, chapter_id=f'H_shelf_{number}_{i}', order_no=i, title=f'Chương {i}: Mở trang sách') for i in range(1, 4)])
            else:
                data = dict(envelope, book=book)
        elif '/chapters/' in path:
            chapter_id = path.rsplit('/', 1)[1]
            number, order = map(int, chapter_id.split('_')[-2:])
            texts = PARAGRAPHS if order == 1 else [f'Nội dung chương {order}.']
            paragraphs, offset = [], 0
            for i, text in enumerate(texts):
                paragraphs.append(dict(paragraph_id=f'P_shelf_{number}_{order}_{i}', order_no=i + 1, text=text, char_start=offset, char_end=offset + len(text)))
                offset += len(text) + 2
            data = dict(envelope, highlight=None, chapter=dict(chapter_id=chapter_id, book_id=f'B_shelf_{number}', order_no=order,
                title=f'Chương {order}: Mở trang sách', text='\n\n'.join(texts), paragraphs=paragraphs))
        else:
            route.fulfill(status=404, json=dict(message='Không có API giả lập'))
            return
        route.fulfill(json=data)
    page.route('**/api/v1/**', handle)
    return requests


def no_overflow(page):
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')


def run(base, output):
    output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel='msedge', headless=True)
        page = browser.new_page(viewport=dict(width=1440, height=1050), reduced_motion='reduce')
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        seed(page); requests = install_api(page)
        page.goto(f'{base}/library?snapshot_id={SNAPSHOT}')
        expect(page.get_by_role('heading', name='Tủ sách của bạn', exact=True)).to_be_visible()
        expect(page.locator('#shelf-reading .bookshelf-book')).to_have_count(3)
        expect(page.locator('#shelf-saved .bookshelf-book')).to_have_count(5)
        expect(page.locator('#shelf-favorites .bookshelf-book')).to_have_count(5)
        assert len(page.locator('.bookshelf-reading-list').evaluate('el => getComputedStyle(el).gridTemplateColumns').split()) == 3
        assert len(page.locator('#shelf-saved ul').evaluate('el => getComputedStyle(el).gridTemplateColumns').split()) == 5
        assert page.locator('.bookshelf-book.card').count() == 0
        expect(page.locator('.bookshelf-main-nav a[aria-current="page"]')).to_have_text('Tủ sách')
        no_overflow(page)
        page.screenshot(path=str(output / 'bookshelf-desktop.png'), full_page=True)
        saved_before = page.evaluate("localStorage.getItem('smartlib_saved_books_v1')")
        history_before = page.evaluate("localStorage.getItem('smartlib_reading_history_v1')")
        page.get_by_role('button', name=f'Bỏ yêu thích: {TITLES[2]}', exact=True).click()
        expect(page.locator('#shelf-favorites .bookshelf-book')).to_have_count(4)
        favorites = page.evaluate("JSON.parse(localStorage.getItem('smartlib_favorites_v1'))")
        assert 'B_shelf_3' not in favorites['favorite_book_ids']
        assert saved_before == page.evaluate("localStorage.getItem('smartlib_saved_books_v1')")
        assert history_before == page.evaluate("localStorage.getItem('smartlib_reading_history_v1')")
        page.locator('#shelf-saved .bookshelf-cover-link').first.click()
        expect(page.get_by_role('heading', name=TITLES[4], exact=True)).to_be_visible()
        page.get_by_role('link', name='Tủ sách', exact=True).click()
        resume = page.locator('#shelf-reading .bookshelf-reading-book').first.get_by_role('link', name='Đọc tiếp', exact=True)
        expect(resume).to_have_attribute('href', re.compile('H_shelf_1_1.*resume=1.*page=3'))
        resume.click()
        expect(page.get_by_role('article')).to_contain_text(PARAGRAPHS[-1])
        expect(page.locator('.reader-page-label')).to_contain_text('Trang 3–4/')
        page.locator('#main-content').focus(); page.keyboard.press('ArrowRight')
        expect(page.locator('.reader-page-label')).to_contain_text('Trang 5–6/')
        page.get_by_role('button', name='Quay lại sách', exact=True).click()
        page.get_by_role('link', name='Tủ sách', exact=True).click()
        expect(page.locator('#shelf-reading .bookshelf-position').first).to_contain_text('Trang 5')
        page.locator('#shelf-reading .bookshelf-reading-book').first.get_by_role('link', name='Đọc tiếp', exact=True).click()
        expect(page.locator('.reader-page-label')).to_contain_text('Trang 5–6/')
        page.reload()
        expect(page.locator('.reader-page-label')).to_contain_text('Trang 5–6/')
        assert not any('/qa' in path for path, _ in requests)
        assert not errors, errors
        print('PASS desktop: three shelves, existing storage, unfavorite, snapshot-bound resume, page turn and reload', flush=True)
        page.close()

        for width, columns in [(820, 3), (390, 2), (375, 2)]:
            mobile = browser.new_page(viewport=dict(width=width, height=900), reduced_motion='reduce')
            seed(mobile); install_api(mobile)
            mobile.goto(f'{base}/library?snapshot_id={SNAPSHOT}')
            expect(mobile.locator('#shelf-saved .bookshelf-book')).to_have_count(5)
            assert len(mobile.locator('#shelf-saved ul').evaluate('el => getComputedStyle(el).gridTemplateColumns').split()) == columns
            no_overflow(mobile)
            mobile.screenshot(path=str(output / f'bookshelf-{width}.png'), full_page=True)
            mobile.close()
        print('PASS responsive: tablet 3 columns, mobile 2 columns, no overflow', flush=True)

        empty = browser.new_page(viewport=dict(width=390, height=844), reduced_motion='reduce')
        seed(empty, empty=True); install_api(empty)
        empty.goto(f'{base}/library')
        expect(empty.locator('.bookshelf-empty')).to_have_count(3)
        expect(empty.get_by_role('link', name='Khám phá sách', exact=False)).to_have_count(3)
        empty.screenshot(path=str(output / 'bookshelf-empty.png'))
        empty.close()
        retired = browser.new_page(viewport=dict(width=1440, height=1000), reduced_motion='reduce')
        seed(retired, retired=True); install_api(retired)
        retired.goto(f'{base}/library?snapshot_id={SNAPSHOT}')
        expect(retired.locator('#shelf-reading .bookshelf-notice')).to_be_visible()
        expect(retired.locator('#shelf-saved .bookshelf-book')).to_have_count(5)
        expect(retired.locator('#shelf-reading .bookshelf-reading-book').first.get_by_role('link', name='Đọc tiếp', exact=True)).to_have_count(0)
        retired.close()
        print('PASS empty shelves and expired snapshot isolation', flush=True)
        mobile = browser.new_page(viewport=dict(width=390, height=844), reduced_motion='reduce')
        seed(mobile); install_api(mobile)
        mobile.goto(f'{base}/read/B_shelf_1/H_shelf_1_1?snapshot_id={SNAPSHOT}')
        expect(mobile.get_by_role('article')).to_contain_text(PARAGRAPHS[-1])
        mobile.evaluate('''() => {
            const p = document.getElementById('paragraph-P_shelf_1_1_6');
            const header = document.querySelector('.reader-topbar').getBoundingClientRect().height;
            scrollTo(0, p.getBoundingClientRect().top + scrollY - header - 20);
        }''')
        mobile.wait_for_function('''() => JSON.parse(localStorage.getItem('smartlib_reading_positions_v1') || '[]')
            .some(p => p.bookId === 'B_shelf_1' && !p.desktop && p.paragraphId === 'P_shelf_1_1_6')''')
        mobile.get_by_role('button', name='Quay lại sách', exact=True).click()
        mobile.get_by_role('link', name='Tủ sách', exact=True).click()
        mobile.locator('#shelf-reading .bookshelf-reading-book').first.get_by_role('link', name='Đọc tiếp', exact=True).click()
        expect(mobile.get_by_role('article')).to_contain_text(PARAGRAPHS[-1])
        mobile.wait_for_function('scrollY > 1000')
        assert mobile.evaluate('''() => {
            const top = document.getElementById('paragraph-P_shelf_1_1_6').getBoundingClientRect().top;
            const header = document.querySelector('.reader-topbar').getBoundingClientRect().height;
            return top > header - 50 && top < header + 65;
        }'''), 'Mobile did not restore the reading paragraph'
        mobile.close()
        print('PASS mobile reading: paragraph bookmark survives Bookshelf/Reader navigation', flush=True)
        direct = browser.new_page(viewport=dict(width=1440, height=1000), reduced_motion='reduce')
        seed(direct, empty=True); install_api(direct)
        direct.goto(f'{base}/read/B_shelf_1/H_shelf_1_1?snapshot_id={SNAPSHOT}&resume=1&page=3')
        expect(direct.locator('.reader-page-label')).to_contain_text('Trang 3–4/')
        direct.close()
        print('PASS resume URL: page number works without a stored bookmark', flush=True)
        blocked = browser.new_page(viewport=dict(width=390, height=844), reduced_motion='reduce')
        blocked.add_init_script("Object.defineProperty(window, 'localStorage', {get() {throw new Error('test storage blocked')}})")
        install_api(blocked)
        blocked.goto(f'{base}/library')
        expect(blocked.locator('.bookshelf-empty')).to_have_count(3)
        blocked.close()
        print('PASS blocked storage: safe empty shelves', flush=True)
        browser.close()
    (output / 'result.json').write_text(json.dumps(dict(status='passed', data_kind='synthetic_fixture'), indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--base-url', default='http://127.0.0.1:3100')
    parser.add_argument('--output-dir', type=Path, default=Path('data/reports/bookshelf-browser'))
    args = parser.parse_args()
    run(args.base_url, args.output_dir)
