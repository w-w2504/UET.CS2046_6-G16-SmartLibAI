"""Catalog browser entry point; the current editorial UI renders batches of 30.

Run local HTTP fixtures with --base-url; optionally check C02 via --demo-url.
Semantic Search continues to have its own check_search_page.py coverage.
"""
import argparse
import json
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from check_explore_editorial import run


def run_demo(browser, base_url):
    page = browser.new_page()
    page.goto(base_url)
    cards = page.locator('.explore-grid .explore-book-card')
    rows = [json.loads(line) for line in
            (Path(__file__).resolve().parents[2] / 'data/raw/sample_batch/catalog.jsonl')
            .read_text(encoding='utf-8-sig').splitlines() if line.strip()]
    expect(cards).to_have_count(len(rows))
    ids = cards.locator('.explore-cover-link').evaluate_all(
        "links => links.map(link => new URL(link.href).pathname.split('/').pop())")
    assert set(ids) == {row['book_id'] for row in rows}
    page.close()
    print('PASS demo: original C02 books with real covers or typographic fallback')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--base-url', default='http://127.0.0.1:3000')
    parser.add_argument('--demo-url')
    parser.add_argument('--output', type=Path, default=Path(tempfile.gettempdir()) / 'smartlib-explore-ui')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='msedge', headless=True)
        run(browser, args.base_url, args.output)
        if args.demo_url:
            run_demo(browser, args.demo_url)
        browser.close()
