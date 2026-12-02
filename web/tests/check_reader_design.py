"""Reader UI checks with synthetic API data; does not touch the RAG service.

Run Vite on :3100, then: python web/tests/check_reader_design.py
"""
import argparse
import json
import re
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import expect, sync_playwright

BOOK = 'B_reader_design'
SNAPSHOT = 'reader-design-v1'
TITLE = 'Những trang sách và hành trình khám phá'
PARAGRAPHS = [f'Đoạn {i + 1}. ' + (
    'Buổi sáng, ánh nắng đi qua ô cửa và dừng lại trên trang sách. '
    'Mỗi câu chuyện mở ra một cách nhìn mới về thế giới. '
    'Người đọc có thể dừng lại, suy ngẫm và tìm thấy những điều quen thuộc trong một góc nhìn khác. '
    'Giữa những dòng chữ, trí tưởng tượng đưa ta đến một miền đất chưa từng đặt chân. 🌿 '
) * 3 for i in range(18)]
BOOK_DATA = dict(book_id=BOOK, work_id='W_reader_design', title=TITLE, authors=['Thư viện SmartLibAI'],
                 summary='Văn bản tổng hợp dùng kiểm tra giao diện đọc sách.', genres=[], topics=[],
                 has_fulltext=True, cover_url=None, sources=[])


def install_api(page, *, fail_chapter=False, snapshot=SNAPSHOT, citation=None):
    requests = []

    def handle(route):
        url = urlparse(route.request.url)
        path = url.path
        requests.append(path)
        envelope = dict(snapshot_id=snapshot, request_id='reader-design-test')
        if path.endswith('/health'):
            data = dict(envelope, catalog_ready=True, search_ready=True, recommend_ready=True, rag_ready=False)
        elif path.endswith('/chapters'):
            data = dict(envelope, book_id=BOOK, items=[dict(chapter_id=f'H_design_{i}', book_id=BOOK,
                        order_no=i, title=f'Chương {i}: Mở ra một thế giới') for i in range(1, 4)])
        elif '/chapters/H_design_' in path:
            if fail_chapter:
                route.fulfill(status=503, json=dict(code='service_unavailable', message='Chương tạm không khả dụng',
                    module='reader', field=None, request_id='reader-design-test'))
                return
            number = int(path.rsplit('_', 1)[1])
            texts = PARAGRAPHS if number == 1 else [f'Nội dung chương {number}. Tiếp tục hành trình đọc sách.']
            paragraphs, offset = [], 0
            for index, text in enumerate(texts):
                paragraphs.append(dict(paragraph_id=f'P_design_{number}_{index}', order_no=index + 1,
                                       text=text, char_start=offset, char_end=offset + len(text)))
                offset += len(text) + 2
            highlight = {key: citation[key] for key in ('chunk_id', 'char_start', 'char_end', 'paragraph_start', 'paragraph_end')} \
                if citation and path.endswith(citation['chapter_id']) and parse_qs(url.query).get('chunk_id') == [citation['chunk_id']] else None
            data = dict(envelope, highlight=highlight, chapter=dict(chapter_id=f'H_design_{number}', book_id=BOOK,
                order_no=number, title=f'Chương {number}: Mở ra một thế giới', text='\n\n'.join(texts), paragraphs=paragraphs))
        elif path.endswith(f'/books/{BOOK}'):
            data = dict(envelope, book={**BOOK_DATA, 'rag_available': citation is not None})
        else:
            route.fulfill(status=404, json=dict(message='Không có dữ liệu kiểm thử'))
            return
        route.fulfill(json=data)
    page.route('**/api/v1/**', handle)
    return requests


def no_overflow(page):
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'Horizontal overflow'


def reader_metrics(page):
    return page.evaluate('''() => {
        const book = document.querySelector('.reader-hardcover').getBoundingClientRect();
        const text = getComputedStyle(document.querySelector('.reader-book-text'));
        const paper = getComputedStyle(document.querySelector('.reader-paper'));
        return {width: book.width, height: book.height, font: text.fontSize,
            columns: text.columnGap, padding: paper.padding, textWidth: text.width};
    }''')


def same_reader_geometry(before, after):
    assert abs(before['width'] - after['width']) < 1, (before, after)
    assert abs(before['height'] - after['height']) < 1, (before, after)
    for key in ['font', 'columns', 'padding', 'textWidth']:
        assert before[key] == after[key], (before, after)


def run(base, output):
    output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel='msedge', headless=True)
        page = browser.new_page(viewport=dict(width=1440, height=1000))
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        requests = install_api(page)
        page.goto(f'{base}/books/{BOOK}?snapshot_id={SNAPSHOT}')
        page.get_by_role('button', name='Đọc ngay', exact=True).click()
        expect(page.locator('.book-opening-overlay')).to_be_visible()
        page.wait_for_timeout(350)
        assert page.locator('.book-opening-cover').evaluate("el => getComputedStyle(el).transform") != 'none'
        page.screenshot(path=str(output / 'opening-3d.png'))
        expect(page.locator('.book-opening-overlay')).to_have_count(0, timeout=15000)
        article = page.get_by_role('article', name='Nội dung chương')
        expect(article).to_contain_text(PARAGRAPHS[-1])
        assert article.locator('p[id]').all_text_contents() == PARAGRAPHS, 'Paragraph loss or duplication'
        assert page.locator('.app-header').count() == 0
        assert page.locator('.reader-assistant').count() == 0
        no_overflow(page)
        assert page.locator('.reader-subbar, .reader-progress, .reader-keyboard-hint').count() == 0
        assert page.locator('.reader-font-controls output').inner_text() == '18px'
        geometry = page.evaluate('''() => {
            const box = selector => document.querySelector(selector).getBoundingClientRect();
            const book = box('.reader-hardcover'), header = box('.reader-topbar');
            const toc = box('.reader-toc-toggle'), previous = box('.reader-page-arrow-prev');
            const next = box('.reader-page-arrow-next'), footer = box('.reader-chapter-navigation');
            const label = box('.reader-page-label');
            const title = box('.reader-book-context strong');
            return {ratio: book.width / innerWidth, gap: book.top - header.bottom,
                bottom: footer.bottom, height: innerHeight, tocTop: toc.top - book.top,
                tocAxis: toc.left + toc.width / 2 - previous.left - previous.width / 2,
                tocGap: book.left - toc.right,
                titleAxis: title.left + title.width / 2 - innerWidth / 2,
                arrowAxis: previous.top + previous.height / 2 - book.top - book.height / 2,
                nextAxis: next.top + next.height / 2 - book.top - book.height / 2,
                footerLeft: footer.left - book.left, footerWidth: footer.width - book.width,
                labelAxis: label.left + label.width / 2 - book.left - book.width / 2,
                bookHeight: book.height / innerHeight};
        }''')
        assert .56 <= geometry['ratio'] <= .60 + .001, geometry
        assert 12 <= geometry['gap'] <= 16, geometry
        assert geometry['tocGap'] >= 40, geometry
        assert abs(geometry['tocAxis'] + 32) < 1, geometry
        assert geometry['bottom'] <= geometry['height'], geometry
        assert geometry['bookHeight'] >= .80, geometry
        for key in ['tocTop', 'titleAxis', 'arrowAxis', 'nextAxis', 'footerLeft', 'footerWidth', 'labelAxis']:
            assert abs(geometry[key]) < 1, (key, geometry)
        assert '%' not in page.locator('.reader-page-label').inner_text()
        page.screenshot(path=str(output / 'desktop-spread.png'))
        label = page.locator('.reader-page-label').inner_text()
        page.get_by_role('button', name='Trang sau', exact=True).click()
        assert page.locator('.reader-page-label').inner_text() != label
        assert 'H_design_1' in page.url, 'A spread turn should not change the chapter'
        page.locator('#main-content').focus()
        page.keyboard.press('ArrowLeft')
        expect(page.locator('.reader-page-label')).to_have_text(label)
        total_pages = int(re.search(r'Trang .+?/(\d+)', label).group(1))
        for _ in range((total_pages + 1) // 2 - 1):
            page.get_by_role('button', name='Trang sau', exact=True).click()
        assert article.locator('p[id]').last.evaluate('''el => {
            const rect = el.getClientRects();
            const viewport = document.querySelector('.reader-page-viewport').getBoundingClientRect();
            return Array.from(rect).some(r => r.left >= viewport.left - 2 && r.right <= viewport.right + 2);
        }'''), 'Last paragraph cannot be reached by pagination'
        page.get_by_role('button', name='Chương sau', exact=True).click()
        expect(article).to_contain_text('Nội dung chương 2')
        page.get_by_role('button', name='Chương trước', exact=True).click()
        expect(article).to_contain_text(PARAGRAPHS[-1])
        page.get_by_role('button', name='Tăng cỡ chữ').click()
        assert article.evaluate('el => getComputedStyle(el).fontSize') == '20px'
        page.get_by_role('button', name='Giấy sepia', exact=True).click()
        assert page.locator('.reader-paper').evaluate('el => getComputedStyle(el).backgroundColor') == 'rgb(248, 241, 227)'
        page.get_by_role('button', name='Ban đêm', exact=True).click()
        assert page.locator('.reader-paper').evaluate('el => getComputedStyle(el).backgroundColor') == 'rgb(31, 28, 26)'
        page.screenshot(path=str(output / 'night-spread.png'))
        page.get_by_role('button', name='Giấy kem', exact=True).click()
        before_assistant = reader_metrics(page)
        page.get_by_role('button', name='Libby', exact=True).click()
        expect(page.get_by_role('heading', name='Trợ lý đọc sách', exact=True)).to_be_visible()
        expect(page.get_by_text('Hỏi đáp chưa sẵn sàng', exact=False)).to_be_visible()
        expect(article).to_contain_text(PARAGRAPHS[-1])
        page.screenshot(path=str(output / 'desktop-assistant.png'))
        page.keyboard.press('Escape')
        expect(page.get_by_role('button', name='Libby', exact=True)).to_be_focused()
        same_reader_geometry(before_assistant, reader_metrics(page))
        page.get_by_role('button', name='Mục lục', exact=True).click()
        page.get_by_role('button', name='2 Chương 2: Mở ra một thế giới', exact=True).click()
        expect(article).to_contain_text('Nội dung chương 2')
        history = page.evaluate("JSON.parse(localStorage.getItem('smartlib_reading_history_v1'))")
        assert history[0]['chapterId'] == 'H_design_2'
        page.get_by_role('button', name='Quay lại sách', exact=True).click()
        expect(page.get_by_role('button', name='Đọc ngay', exact=True)).to_be_visible()
        assert f'/books/{BOOK}' in page.url
        assert not any('/qa' in url for url in requests)
        assert not errors, errors
        print('PASS desktop: opening, text integrity, pagination, keyboard, fonts, tones, AI drawer, history, closing', flush=True)

        for width, height in [(390, 844), (375, 812), (844, 390)]:
            mobile = browser.new_page(viewport=dict(width=width, height=height), reduced_motion='reduce')
            install_api(mobile)
            mobile.goto(f'{base}/read/{BOOK}/H_design_1?snapshot_id={SNAPSHOT}')
            article = mobile.get_by_role('article', name='Nội dung chương')
            expect(article).to_contain_text(PARAGRAPHS[-1])
            assert article.evaluate('el => getComputedStyle(el).columnCount') == 'auto'
            no_overflow(mobile)
            for size in range(20, 29, 2):
                mobile.get_by_role('button', name='Tăng cỡ chữ').click()
                expect(mobile.locator('.reader-font-controls output')).to_have_text(f'{size}px')
            expect(article).to_have_css('font-size', '28px')
            no_overflow(mobile)
            mobile.get_by_role('button', name='Libby', exact=True).click()
            close = mobile.get_by_role('button', name='Đóng Libby', exact=True)
            expect(close).to_be_focused()
            expect(mobile.locator('#reader-assistant')).not_to_have_attribute('aria-modal', 'true')
            mobile.keyboard.press('Escape')
            expect(mobile.get_by_role('button', name='Libby', exact=True)).to_be_focused()
            mobile.screenshot(path=str(output / f'mobile-{width}.png'))
            mobile.close()
        print('PASS mobile: 375px, 390px, landscape, 28px text, no overflow, drawer keyboard', flush=True)

        for fail in [False, True]:
            reduced = browser.new_page(viewport=dict(width=1280, height=900), reduced_motion='reduce')
            install_api(reduced, fail_chapter=fail)
            reduced.goto(f'{base}/books/{BOOK}?snapshot_id={SNAPSHOT}')
            reduced.get_by_role('button', name='Đọc ngay', exact=True).click()
            expect(reduced.locator('.book-opening-overlay')).to_have_count(0, timeout=5000)
            if fail:
                expect(reduced.get_by_role('alert')).to_contain_text('Chương tạm không khả dụng')
            else:
                expect(reduced.get_by_role('article')).to_contain_text(PARAGRAPHS[-1])
            reduced.close()
        print('PASS reduced motion and loading error transition recovery', flush=True)
        for width in [1100, 1600, 1920]:
            wide = browser.new_page(viewport=dict(width=width, height=1000), reduced_motion='reduce')
            install_api(wide)
            wide.goto(f'{base}/read/{BOOK}/H_design_1?snapshot_id={SNAPSHOT}')
            expect(wide.get_by_role('article')).to_contain_text(PARAGRAPHS[-1])
            before = reader_metrics(wide)
            for _ in range(2):
                wide.get_by_role('button', name='Libby', exact=True).click()
                expect(wide.get_by_role('heading', name='Trợ lý đọc sách', exact=True)).to_be_visible()
                expect(wide.get_by_role('article')).to_contain_text(PARAGRAPHS[-1])
                no_overflow(wide)
                wide.keyboard.press('Escape')
                expect(wide.locator('.reader-assistant')).to_have_count(0)
                same_reader_geometry(before, reader_metrics(wide))
            wide.close()
        print('PASS assistant: chapter stays readable and layout restores at 1100, 1440, 1600, 1920px', flush=True)
        browser.close()
    (output / 'result.json').write_text(json.dumps(dict(status='passed', data_kind='synthetic_fixture'), indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--base-url', default='http://127.0.0.1:3100')
    parser.add_argument('--output-dir', type=Path, default=Path(tempfile.gettempdir()) / 'smartlib-reader-design')
    args = parser.parse_args()
    run(args.base_url, args.output_dir)
