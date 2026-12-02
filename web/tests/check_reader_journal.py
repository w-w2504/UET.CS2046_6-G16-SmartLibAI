"""Synthetic Reader annotations/bookmarks/themes/prefetch and mobile regression."""
import argparse
import json
from pathlib import Path
from playwright.sync_api import expect, sync_playwright
from check_reader_design import BOOK, SNAPSHOT, PARAGRAPHS, install_api


def select(page, paragraph=0, start=0, end=100, last=None):
    page.evaluate('''({paragraph, start, end, last}) => {
        const first = document.querySelectorAll('.reader-book-text p[id]')[paragraph];
        const final = document.querySelectorAll('.reader-book-text p[id]')[last ?? paragraph];
        const locate = (el, offset) => {
            const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
            let node; while (node = walker.nextNode()) { if (offset <= node.length) return [node, offset]; offset -= node.length; }
            throw Error('Selection offset missing');
        };
        const [a, x] = locate(first, start), [b, y] = locate(final, end);
        const range = document.createRange(); range.setStart(a, x); range.setEnd(b, y);
        const selection = getSelection(); selection.removeAllRanges(); selection.addRange(range);
        document.dispatchEvent(new MouseEvent('mouseup', {bubbles:true}));
    }''', dict(paragraph=paragraph, start=start, end=end, last=last))


def run(base, output):
    output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel='msedge', headless=True)
        page = browser.new_page(viewport=dict(width=1440, height=1000), reduced_motion='reduce')
        errors = []; page.on('pageerror', lambda error: errors.append(str(error)))
        requests = install_api(page)
        url = f'{base}/read/{BOOK}/H_design_1?snapshot_id={SNAPSHOT}'
        page.goto(url)
        article = page.get_by_role('article', name='Nội dung chương')
        expect(article).to_contain_text(PARAGRAPHS[-1])
        cover_edge = page.locator('.reader-hardcover').evaluate('el => getComputedStyle(el).backgroundColor')
        assert '/api/v1/chapters/H_design_2' not in requests, 'Prefetch started before 70%'
        select(page)
        toolbar = page.get_by_role('toolbar', name='Bôi màu và ghi chú')
        expect(toolbar).to_be_visible()
        assert 'AI' not in toolbar.inner_text()
        page.get_by_role('button', name='Bôi màu vàng kem', exact=True).click()
        expect(page.locator('mark.reader-highlight')).to_have_count(1)
        page.get_by_role('button', name='Ghi chú', exact=True).click()
        page.get_by_label('Ghi chú của bạn', exact=True).fill('Một ghi chú cá nhân — không gửi AI.')
        assert page.locator('.reader-selection-popover').bounding_box()['y'] >= 0
        page.screenshot(path=str(output / 'reader-note-editor.png'))
        page.get_by_role('button', name='Lưu ghi chú', exact=True).click()
        expect(page.locator('mark.has-note')).to_have_count(1)
        page.keyboard.press('Escape')
        page.get_by_role('button', name='Đánh dấu trang', exact=True).click()
        expect(page.locator('.reader-ribbon')).to_be_visible()
        page.screenshot(path=str(output / 'reader-light-ribbon.png'))
        page.reload()
        expect(page.locator('mark.has-note')).to_have_count(1)
        expect(page.locator('.reader-ribbon')).to_be_visible()
        page.locator('mark').click()
        stored_bookmarks = page.evaluate("localStorage.getItem('smartlib_reader_bookmarks_v1')")
        expect(toolbar).to_be_visible()
        page.get_by_role('button', name='Bôi màu xanh lá', exact=True).click()
        page.get_by_role('button', name='Ghi chú', exact=True).click()
        expect(page.get_by_label('Ghi chú của bạn', exact=True)).to_have_value('Một ghi chú cá nhân — không gửi AI.')
        page.get_by_label('Ghi chú của bạn', exact=True).fill('Ghi chú đã sửa.')
        page.get_by_role('button', name='Lưu ghi chú', exact=True).click()
        page.screenshot(path=str(output / 'reader-highlight-toolbar.png'))
        page.keyboard.press('Escape')
        page.get_by_role('button', name='Ban đêm', exact=True).click()
        expect(page.locator('.reader-paper')).to_have_css('background-color', 'rgb(28, 25, 23)')
        assert page.locator('.reader-hardcover').evaluate('el => getComputedStyle(el).backgroundColor') == cover_edge
        assert 'rgb(42, 38, 36)' in page.locator('.reader-hardcover').evaluate("el => getComputedStyle(el, '::before').backgroundImage")
        assert page.locator('.reader-ribbon').evaluate("el => getComputedStyle(el).backgroundColor") == 'rgb(176, 137, 104)'
        assert page.locator('body').evaluate('el => getComputedStyle(el).backgroundColor') == 'rgb(20, 18, 16)'
        page.screenshot(path=str(output / 'reader-night-ribbon.png'))
        page.get_by_role('button', name='Giấy sepia', exact=True).click()
        expect(page.locator('.reader-paper')).to_have_css('background-color', 'rgb(244, 236, 216)')
        page.get_by_role('button', name='Giấy kem', exact=True).click()
        page.locator('mark').click()
        page.get_by_role('button', name='Xóa highlight và ghi chú', exact=True).click()
        expect(page.locator('mark')).to_have_count(0)
        assert article.locator('p[id]').all_text_contents() == PARAGRAPHS
        # Multiple paragraphs, Unicode and overlapping replacement keep source text intact.
        select(page, start=8, end=50, last=1)
        page.get_by_role('button', name='Bôi màu hồng đất', exact=True).click()
        expect(page.locator('mark')).to_have_count(2)
        page.keyboard.press('Escape')
        select(page, start=20, end=90)
        page.get_by_role('button', name='Bôi màu xanh dương', exact=True).click()
        expect(page.locator('mark')).to_have_count(1)
        assert article.locator('p[id]').all_text_contents() == PARAGRAPHS
        stored_annotations = page.evaluate("localStorage.getItem('smartlib_reader_annotations_v1')")
        page.keyboard.press('Escape')
        page.get_by_role('button', name='Bỏ đánh dấu trang', exact=True).click()
        expect(page.locator('.reader-ribbon')).to_have_count(0)
        print('PASS annotations: four colors, note edit/delete, reload, multi-paragraph, text integrity; ribbon; all themes', flush=True)

        # Pagination must keep count/geometry; next chapter is fetched once after 70%.
        pages = int(page.locator('.reader-page-label').inner_text().rsplit('/', 1)[1])
        while True:
            label = page.locator('.reader-page-label').inner_text()
            numbers = label.split('Trang ')[1].split('/')[0].split('–')
            if int(numbers[-1]) / pages >= .7: break
            page.get_by_role('button', name='Trang sau', exact=True).click()
        page.wait_for_function('''() => performance.getEntriesByType('resource').some(r => r.name.includes('/chapters/H_design_2'))''')
        assert requests.count('/api/v1/chapters/H_design_2') == 1
        page.get_by_role('button', name='Chương sau', exact=True).click()
        expect(article).to_contain_text('Nội dung chương 2')
        assert requests.count('/api/v1/chapters/H_design_2') == 1
        expect(page.locator('mark')).to_have_count(0)
        assert not any('/qa' in path for path in requests)
        assert not errors, errors
        print('PASS prefetch: only after 70%, reused without duplicate request; no annotation leakage or AI call', flush=True)
        page.close()
        mobile = browser.new_page(viewport=dict(width=390, height=844), reduced_motion='reduce')
        mobile_requests = install_api(mobile); mobile.goto(url)
        expect(mobile.get_by_role('article')).to_contain_text(PARAGRAPHS[-1])
        assert mobile.locator('.reader-book-text').evaluate('el => getComputedStyle(el).columnCount') == 'auto'
        assert not mobile.get_by_role('button', name='Trang sau', exact=True).is_visible()
        for name in ['Mục lục', 'Chương trước', 'Chương sau', 'Trợ lý AI']:
            rect = mobile.get_by_role('button', name=name, exact=True).bounding_box()
            assert rect and rect['y'] >= 760 and rect['y'] + rect['height'] <= 845, (name, rect)
        mobile.get_by_role('button', name='Mục lục', exact=True).click()
        expect(mobile.get_by_role('navigation', name='Danh sách chương')).to_be_visible()
        mobile.keyboard.press('Escape')
        mobile.get_by_role('button', name='Ban đêm', exact=True).click()
        mobile.get_by_role('button', name='Đánh dấu trang', exact=True).click()
        mobile.screenshot(path=str(output / 'reader-mobile-night.png'))
        assert mobile.evaluate('document.documentElement.scrollWidth <= innerWidth')
        select(mobile, end=40)
        expect(mobile.get_by_role('toolbar', name='Bôi màu và ghi chú')).to_be_visible()
        mobile.get_by_role('button', name='Bôi màu vàng kem', exact=True).click()
        expect(mobile.locator('mark')).to_have_count(1)
        mobile.get_by_role('button', name='Ghi chú', exact=True).click()
        mobile.get_by_label('Ghi chú của bạn', exact=True).fill('Ghi chú trên điện thoại')
        assert mobile.locator('.reader-selection-popover').bounding_box()['y'] >= 0
        mobile.get_by_role('button', name='Lưu ghi chú', exact=True).click()
        expect(mobile.locator('mark.has-note')).to_have_count(1)
        mobile.keyboard.press('Escape')
        mobile.evaluate('''() => {
            const el = document.querySelector('.reader-page-viewport');
            scrollTo(0, el.getBoundingClientRect().top + scrollY + el.offsetHeight * .72 - innerHeight);
        }''')
        mobile.wait_for_function("performance.getEntriesByType('resource').some(r => r.name.includes('/chapters/H_design_2'))")
        assert mobile_requests.count('/api/v1/chapters/H_design_2') == 1
        mobile.close()
        print('PASS mobile: single page, bottom dock, TOC, ribbon, text selection, night and no overflow', flush=True)
        blocked = browser.new_page(viewport=dict(width=1440, height=1000), reduced_motion='reduce')
        blocked.add_init_script("Object.defineProperty(window, 'localStorage', {get() {throw Error('storage unavailable test')}})")
        install_api(blocked); blocked.goto(url)
        expect(blocked.get_by_role('article')).to_contain_text(PARAGRAPHS[-1])
        select(blocked, end=40)
        blocked.get_by_role('button', name='Bôi màu vàng kem', exact=True).click()
        expect(blocked.locator('mark')).to_have_count(1)
        blocked.keyboard.press('Escape')
        blocked.get_by_role('button', name='Đánh dấu trang', exact=True).click()
        expect(blocked.locator('.reader-ribbon')).to_be_visible()
        blocked.close()
        isolated = browser.new_page(viewport=dict(width=1440, height=1000), reduced_motion='reduce')
        isolated.add_init_script("localStorage.setItem('smartlib_reader_annotations_v1', %s); localStorage.setItem('smartlib_reader_bookmarks_v1', %s);" %
            (json.dumps(stored_annotations), json.dumps(stored_bookmarks)))
        install_api(isolated, snapshot='reader-another-v1'); isolated.goto(url.replace(SNAPSHOT, 'reader-another-v1'))
        expect(isolated.get_by_role('article')).to_contain_text(PARAGRAPHS[-1])
        expect(isolated.locator('mark')).to_have_count(0)
        expect(isolated.locator('.reader-ribbon')).to_have_count(0)
        isolated.close()
        print('PASS journal: storage-blocked session fallback and snapshot isolation', flush=True)
        browser.close()
    (output / 'result.json').write_text(json.dumps(dict(status='passed', data_kind='synthetic_fixture')))

if __name__ == '__main__':
    parser = argparse.ArgumentParser(); parser.add_argument('--base-url', default='http://127.0.0.1:3102')
    parser.add_argument('--output-dir', type=Path, default=Path('reader-journal-evidence'))
    args = parser.parse_args(); run(args.base_url, args.output_dir)
