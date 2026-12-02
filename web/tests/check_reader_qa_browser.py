"""Exercise the Reader's QA form and citation navigation with a synthetic API."""

import argparse
import re

from playwright.sync_api import expect, sync_playwright

from check_reader_design import BOOK, PARAGRAPHS, SNAPSHOT, install_api


def run(base_url):
    paragraph = PARAGRAPHS[-2]
    offset = sum(len(text) + 2 for text in PARAGRAPHS[:-2])
    quote = paragraph[10:48]
    source = dict(label='C1', book_id=BOOK, snapshot_id=SNAPSHOT, chapter_id='H_design_1',
                  chunk_id='K_design_qa', paragraph_start=len(PARAGRAPHS) - 1, paragraph_end=len(PARAGRAPHS) - 1,
                  char_start=offset + 10, char_end=offset + 48, quote=quote)
    question = 'Nhân vật làm gì trong chương đầu?'
    result = dict(snapshot_id=SNAPSHOT, request_id='qa-browser-test')
    calls = []

    def qa_response(route):
        payload = route.request.post_data_json
        calls.append(payload)
        if len(calls) == 1:
            route.fulfill(status=503, json=dict(message='Hệ thống hỏi đáp đang bận'))
        elif len(calls) == 2:
            route.fulfill(json={**result, 'status': 'answered', 'message': None,
                                'answer': 'Câu trả lời dựa trên chương đầu. [C1]', 'citations': [source]})
        else:
            route.fulfill(json={**result, 'status': 'insufficient_evidence', 'answer': '',
                                'message': 'Chưa tìm được đoạn đủ căn cứ để trả lời', 'citations': []})

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='msedge', headless=True)
        page = browser.new_page(viewport={'width': 1440, 'height': 1000}, reduced_motion='reduce')
        install_api(page, citation=source)
        page.route('**/api/v1/qa', qa_response)
        page.goto(f'{base_url}/read/{BOOK}/H_design_2?snapshot_id={SNAPSHOT}')
        article = page.get_by_role('article')
        expect(article).to_contain_text('Nội dung chương 2')
        page.get_by_role('button', name='Libby', exact=True).click()
        field = page.get_by_label('Hỏi Libby về cuốn sách này')
        send = page.get_by_role('button', name='Gửi câu hỏi', exact=True)
        expect(send).to_be_disabled()
        field.fill('a' * 1001)
        expect(send).to_be_disabled()
        field.fill(question)
        send.click()
        expect(page.get_by_role('alert')).to_contain_text('Hệ thống hỏi đáp đang bận')
        expect(page.locator('.reader-chat-question')).to_contain_text(question)
        expect(article).to_contain_text('Nội dung chương 2')
        page.get_by_role('button', name='Thử lại', exact=True).click()
        answer = page.locator('.reader-chat-answer')
        expect(answer).to_contain_text('Câu trả lời dựa trên chương đầu.')
        answer.get_by_role('button', name='Mở trích dẫn 1', exact=True).click()
        expect(page).to_have_url(re.compile(r'/H_design_1\?snapshot_id=.*&chunk_id=K_design_qa$'))
        marked = article.locator('.reader-citation-highlight')
        expect(marked).to_have_text(quote)
        assert marked.evaluate('node => [...node.getClientRects()].some(rect => {'
                               'const page = node.closest(".reader-page-viewport").getBoundingClientRect();'
                               'return rect.right > page.left && rect.left < page.right; })')
        page.get_by_role('button', name='Quay lại câu trả lời').click()
        expect(answer).to_contain_text('Câu trả lời dựa trên chương đầu.')
        assert calls == [{'book_id': BOOK, 'snapshot_id': SNAPSHOT, 'question': question,
                          'current_chapter_id': 'H_design_2'}] * 2
        field.fill('Một câu hỏi thiếu căn cứ')
        send.click()
        expect(page.get_by_text('Chưa tìm được đoạn đủ căn cứ để trả lời')).to_be_visible()
        expect(page.locator('.reader-chat-turn').last.locator('.reader-chat-citation-badge')).to_have_count(0)
        assert len(calls) == 3
        browser.close()
    print('PASS Reader QA: pinned request, manual retry, precise citation navigation, return to answer and no-evidence notice')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--base-url', default='http://127.0.0.1:3000')
    run(parser.parse_args().base_url)
