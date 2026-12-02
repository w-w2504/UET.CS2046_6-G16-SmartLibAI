"""Editorial drawer presentation and existing RAG/citation integration with synthetic fixtures."""
import argparse
from pathlib import Path
from playwright.sync_api import expect, sync_playwright
from check_reader_design import BOOK, SNAPSHOT, BOOK_DATA, install_api


def run(base, output, widths=(1440, 390)):
    output.mkdir(parents=True, exist_ok=True)
    citation = dict(book_id=BOOK, snapshot_id=SNAPSHOT, chapter_id='H_design_2', label='C1', chunk_id='K_chat_2',
        char_start=0, char_end=10, paragraph_start=1, paragraph_end=1,
        quote=('Mỗi câu chuyện mở ra một cách nhìn mới về thế giới và hành trình đọc sách. ' * 8))
    metadata = dict(book_id=BOOK, snapshot_id=SNAPSHOT, label='C3', quote='Thư viện SmartLibAI', field='authors',
        source_id='S_chat_metadata', source_type='book_metadata')
    with sync_playwright() as p:
        browser = p.chromium.launch(channel='msedge', headless=True)
        for width in widths:
            page = browser.new_page(viewport=dict(width=width, height=1000), reduced_motion='reduce')
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            install_api(page, citation=citation)
            payloads = []
            def answer(route):
                payloads.append(route.request.post_data_json)
                route.fulfill(json=dict(snapshot_id=SNAPSHOT, request_id=f'chat-{len(payloads)}',
                    status='answered', answer='Một câu trả lời dựa trên đoạn trích [C1]. Tác giả được ghi nhận [C3].',
                    message=None, citations=[citation, metadata]))
            page.route('**/api/v1/qa', answer)
            page.goto(f'{base}/read/{BOOK}/H_design_1?snapshot_id={SNAPSHOT}')
            expect(page.get_by_role('article')).to_contain_text('Đoạn 1')
            page.get_by_role('button', name='Libby', exact=True).click()
            aside = page.locator('#reader-assistant')
            expect(aside.get_by_role('heading', name='Libby', exact=True)).to_be_visible()
            expect(aside.locator('.reader-chat-context')).to_have_text('Đang đọc cùng bạn: ' + BOOK_DATA['title'] + '· Chương 1')
            query = page.get_by_label('Hỏi Libby về cuốn sách này', exact=True)
            query.fill('Một câu hỏi')
            query.press('Shift+Enter')
            query.press('x')
            assert not payloads
            query.press('Enter')
            expect(aside.locator('.reader-chat-answer')).to_have_count(1)
            expect(query).to_have_value('')
            assert len(payloads) == 1 and payloads[0]['question'] == 'Một câu hỏi\nx'
            assert payloads[0]['book_id'] == BOOK and payloads[0]['snapshot_id'] == SNAPSHOT
            expect(aside.locator('.reader-chat-question')).to_have_text('Bạn: Một câu hỏi\nx', use_inner_text=True)
            badges = aside.locator('.reader-chat-citation-badge')
            expect(badges).to_have_count(2)
            assert badges.all_text_contents() == ['1', '2']
            expect(badges.nth(1)).to_have_attribute('href', f'/books/{BOOK}?snapshot_id={SNAPSHOT}#book-authors')
            expect(badges.nth(1)).to_have_attribute('target', '_blank')
            source_card = aside.locator('.reader-chat-citations').first
            expect(source_card).to_have_attribute('open', '')
            source_card.locator('summary').click()
            expect(source_card.locator('ol')).not_to_be_visible()
            source_card.locator('summary').click()
            quote = source_card.locator('.reader-chat-quote').first
            before = quote.bounding_box()['height']
            quote.click()
            expect(quote).to_have_attribute('aria-expanded', 'true')
            assert quote.bounding_box()['height'] > before
            quote.click()
            expect(quote).to_have_attribute('aria-expanded', 'false')
            page.get_by_role('button', name='Đóng Libby', exact=True).click()
            page.get_by_role('button', name='Libby', exact=True).click()
            expect(aside.locator('.reader-chat-turn')).to_have_count(1)
            page.get_by_role('button', name='Tóm tắt diễn biến chương này', exact=True).click()
            expect(aside.locator('.reader-chat-turn')).to_have_count(2)
            expect(aside.locator('.reader-chat-answer')).to_have_count(2)
            expect(query).to_have_value('')
            assert len(payloads) == 2 and 'Chương 1: Mở ra một thế giới' in payloads[-1]['question']
            assert payloads[0]['current_chapter_id'] == payloads[1]['current_chapter_id'] == 'H_design_1'
            assert set(payloads[0]) == set(payloads[1]) == {'book_id', 'snapshot_id', 'current_chapter_id', 'question'}
            for name, bg in [('Giấy kem', 'rgb(250, 248, 245)'), ('Giấy sepia', 'rgb(242, 233, 216)'), ('Ban đêm', 'rgb(22, 20, 19)')]:
                page.get_by_role('button', name=name, exact=True).click()
                expect(aside).to_have_css('background-color', bg)
                geometry = aside.evaluate('''el => {
                    const panel = el.getBoundingClientRect();
                    const composer = el.querySelector('.reader-chat-composer').getBoundingClientRect();
                    const messages = el.querySelector('.reader-chat-messages');
                    return {bottom: panel.bottom - composer.bottom, height: messages.clientHeight};
                }''')
                assert abs(geometry['bottom']) <= 2 and geometry['height'] > 20, geometry
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                page.screenshot(path=str(output / f'chat-{width}-{name}.png'))
            query.fill('x' * 1001)
            expect(page.get_by_role('button', name='Gửi câu hỏi', exact=True)).to_be_disabled()
            expect(page.get_by_text('Câu hỏi tối đa 1000 ký tự.', exact=True)).to_be_visible()
            query.fill('Dòng 1\nDòng 2\nDòng 3\nDòng 4')
            assert query.bounding_box()['height'] > 44
            # Keep the original chapter/chunk callback and highlight validation.
            badges.first.click()
            page.wait_for_url('**/H_design_2?**')
            expect(page.locator('.reader-citation-highlight')).to_be_visible()
            assert 'chunk_id=K_chat_2' in page.url
            assert not errors, errors
            page.close()
            print(f'PASS {width}px: context/history, Enter/Shift+Enter, quick chip sends once, numbered chapter+metadata citations, quote/card collapse, pinned composer, 3 themes, limit and original citation navigation', flush=True)
        browser.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--base-url', default='http://localhost:3106')
    parser.add_argument('--output-dir', type=Path, default=Path('tmp/reader-chat-ui'))
    parser.add_argument('--widths', type=int, nargs='+', default=[1440, 390])
    args = parser.parse_args()
    run(args.base_url, args.output_dir, args.widths)
