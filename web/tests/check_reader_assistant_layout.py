"""Non-modal AI assistant: reading, page turns, annotations, bookmarks and mobile dock."""
import argparse
from pathlib import Path
from playwright.sync_api import expect, sync_playwright
from check_reader_design import BOOK, SNAPSHOT, BOOK_DATA, PARAGRAPHS, install_api
from check_reader_journal import select


def run(base, output):
    output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel='msedge', headless=True)
        for width in [1440, 1280, 1024, 900, 390]:
            page = browser.new_page(viewport=dict(width=width, height=1000), reduced_motion='reduce')
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            requests = install_api(page)
            page.route(f'**/api/v1/books/{BOOK}?*', lambda route: route.fulfill(json=dict(
                snapshot_id=SNAPSHOT, request_id='assistant-layout', book=dict(BOOK_DATA, rag_available=True))))
            qa_payloads = []
            def qa(route):
                qa_payloads.append(route.request.post_data_json)
                route.fulfill(json=dict(snapshot_id=SNAPSHOT, request_id='assistant-qa-fixture',
                    status='insufficient_evidence', answer='', citations=[], message='Chưa đủ dẫn chứng để trả lời.'))
            page.route('**/api/v1/qa', qa)
            url = f'{base}/read/{BOOK}/H_design_1?snapshot_id={SNAPSHOT}'
            page.goto(url)
            article = page.get_by_role('article', name='Nội dung chương')
            expect(article).to_contain_text(PARAGRAPHS[-1])
            closed_width = page.locator('.reader-hardcover').bounding_box()['width']
            page.get_by_role('button', name='Libby', exact=True).click()
            assistant = page.locator('#reader-assistant')
            expect(assistant).to_be_visible()
            expect(assistant).not_to_have_attribute('aria-modal', 'true')
            expect(page.locator('.reader-assistant-scrim')).to_have_count(0)
            expect(page.get_by_label('Hỏi Libby về cuốn sách này', exact=True)).to_be_visible()
            assert article.locator('p[id]').all_text_contents() == PARAGRAPHS
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), width
            book = page.locator('.reader-hardcover').bounding_box()
            panel = assistant.bounding_box()
            if width >= 900:
                assert book['x'] + book['width'] <= panel['x'] + 1, (width, book, panel)
                assert book['width'] <= closed_width + 1, (width, book, closed_width)
                label = page.locator('.reader-page-label').inner_text()
                page.get_by_role('button', name='Trang sau', exact=True).click()
                assert page.locator('.reader-page-label').inner_text() != label
                page.locator('#main-content').focus()
                page.keyboard.press('ArrowLeft')
                expect(page.locator('.reader-page-label')).to_have_text(label)
            else:
                assert panel['y'] > book['y'] + 180, (book, panel)
                dock = page.get_by_role('button', name='Libby', exact=True).bounding_box()
                assert panel['y'] + panel['height'] <= dock['y'] + 1

            page.get_by_role('button', name='Đánh dấu trang', exact=True).click()
            expect(page.locator('.reader-ribbon')).to_be_visible()
            expect(assistant).to_be_visible()
            page.get_by_role('button', name='Bỏ đánh dấu trang', exact=True).click()
            expect(page.locator('.reader-ribbon')).to_have_count(0)
            select(page, end=70)
            expect(page.get_by_role('toolbar', name='Bôi màu và ghi chú')).to_be_visible()
            page.get_by_role('button', name='Bôi màu vàng kem', exact=True).click()
            expect(page.locator('mark')).to_have_count(1)
            page.get_by_role('button', name='Ghi chú', exact=True).click()
            page.get_by_label('Ghi chú của bạn', exact=True).fill('Ghi chú khi trợ lý đang mở.')
            page.get_by_role('button', name='Lưu ghi chú', exact=True).click()
            expect(page.locator('mark.has-note')).to_have_count(1)
            question = page.get_by_label('Hỏi Libby về cuốn sách này', exact=True)
            question.fill('Cuốn sách nói về điều gì?')
            label = page.locator('.reader-page-label').inner_text()
            question.press('ArrowRight')
            expect(page.locator('.reader-page-label')).to_have_text(label)
            page.get_by_role('button', name='Gửi câu hỏi', exact=True).click()
            expect(assistant).to_contain_text('Chưa đủ dẫn chứng để trả lời.')
            assert len(qa_payloads) == 1 and qa_payloads[0]['book_id'] == BOOK
            page.get_by_role('button', name='Ban đêm', exact=True).click()
            expect(assistant).to_have_css('background-color', 'rgb(22, 20, 19)')
            if width in [1440, 390]:
                page.screenshot(path=str(output / f'assistant-{width}.png'))
            page.get_by_role('button', name='Đóng Libby', exact=True).click()
            expect(assistant).to_have_count(0)
            expect(page.locator('mark.has-note')).to_have_count(1)
            assert not errors, errors
            page.close()
            print(f'PASS reader {width}px: non-modal AI, reading/page turns, ribbon, highlight/note, mocked QA, night, close and no overflow', flush=True)
        browser.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--base-url', default='http://localhost:3105')
    parser.add_argument('--output-dir', type=Path, default=Path('tmp/final-ui-check/reader-assistant'))
    args = parser.parse_args()
    run(args.base_url, args.output_dir)
