"""Check the homepage against HTTP fixtures and the default C02 demo."""
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright


SID = "c15-fixture"
BOOKS = [
    dict(book_id=f"TEST_{i:02}", work_id=f"WORK_{i:02}", title=f"Sách {i:02}",
         authors=["An"], genres=["fiction"], summary="Dữ liệu kiểm thử",
         cover_url=None, has_fulltext=i == 0)
    for i in range(25)
]


def run_http(browser, base_url="http://127.0.0.1:3000"):
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    calls = []
    state = {"mismatch": True, "shorter": False, "no_candidates": False}

    def respond(route):
        url = urlsplit(route.request.url)
        path = url.path.removeprefix("/api/v1")
        params = parse_qs(url.query)
        payload = route.request.post_data_json if route.request.method == "POST" else None
        calls.append((path, params, payload))
        envelope = dict(snapshot_id=SID, request_id="00000000-0000-4000-8000-000000000001")
        if path == "/health":
            route.fulfill(json=dict(envelope, catalog_ready=True, search_ready=True,
                                    recommend_ready=True, rag_ready=False))
        elif path == "/books":
            assert params["limit"] == ["20"]
            assert params["snapshot_id"] == [SID]
            assert not {"authors", "genres", "has_fulltext"}.intersection(params)
            if state["mismatch"]:
                envelope["snapshot_id"] = "different"
            offset = int(params["offset"][0])
            items = BOOKS[:5] if state["shorter"] else BOOKS
            route.fulfill(json=dict(envelope, items=items[offset:offset + 20], total=len(items), offset=offset, limit=20))
        elif path == "/search":
            items = BOOKS[:1] if payload["filters"].get("has_fulltext") else BOOKS[2:6]
            route.fulfill(json=dict(envelope, status="weak_match", message=None,
                                    items=[dict(book, rank=i) for i, book in enumerate(items, 1)]))
        elif path == "/recommend":
            assert payload["seed_book_ids"] == ["TEST_00"]
            items = [] if state["no_candidates"] else [BOOKS[23], BOOKS[1]]
            route.fulfill(json=dict(envelope, status="ok" if items else "no_candidates", message=None,
                                    items=[dict(book, rank=i) for i, book in enumerate(items, 1)]))
        elif path.startswith("/books/"):
            assert params["snapshot_id"] == [SID]
            book = next(b for b in BOOKS if b["book_id"] == path.split("/")[-1])
            route.fulfill(json=dict(envelope, book=dict(book, topics=[], sources=[], language="vi",
                                                        rag_available=False)))
        else:
            route.fulfill(status=404)

    page.route("**/api/v1/**", respond)
    url = base_url + "/?snapshot_id=" + SID
    page.goto(url)
    expect(page.get_by_role("alert")).to_contain_text("Danh mục trả về dữ liệu khác phiên bản")
    assert page.locator("[tabindex='-1']:focus").count() == 1
    state["mismatch"] = False
    page.get_by_role("button", name="Thử lại").click()
    cards = page.locator(".book-grid article")
    expect(cards).to_have_count(20)
    expect(page.locator("header").get_by_role("link", name="Tủ sách", exact=True)).to_be_visible()
    expect(page.locator("header").get_by_role("link")).to_have_count(2)
    expect(page.locator("#catalog-filter-form")).to_have_count(0)
    toolbar = page.locator(".home-toolbar")
    expect(toolbar.get_by_role("heading", name="Khám phá những cuốn sách")).to_be_visible()
    expect(toolbar.get_by_role("searchbox")).to_have_count(1)
    assert toolbar.evaluate("el => el.querySelector('form').offsetWidth < el.offsetWidth * 0.36")
    assert page.locator(".home-book-grid").evaluate("el => getComputedStyle(el).gridTemplateColumns.split(' ').length") == 5
    expect(cards.first.get_by_role("button")).to_have_count(0)
    expect(cards.first).to_have_text("Sách 00")
    expect(cards.first.locator(".book-cover")).to_be_visible()

    cards.last.get_by_role("link").scroll_into_view_if_needed()
    scroll = page.evaluate("window.scrollY")
    assert scroll > 0
    cards.last.get_by_role("link").click()
    page.wait_for_url("**/books/TEST_19?snapshot_id=" + SID)
    expect(page.get_by_text("Dữ liệu kiểm thử")).to_be_visible()
    expect(page.get_by_role("button", name="Đọc sách")).to_be_disabled()
    page.go_back()
    expect(cards).to_have_count(20)
    page.wait_for_function("y => Math.abs(window.scrollY - y) <= 2", arg=scroll)
    page.go_forward()
    page.wait_for_url("**/books/TEST_19?snapshot_id=" + SID)
    page.go_back()
    expect(cards).to_have_count(20)

    page.get_by_role("button", name="Trang sau").click()
    expect(cards).to_have_count(5)
    state["shorter"] = True
    page.reload()
    expect(page.get_by_text("Trang này không còn sách")).to_be_visible()
    page.get_by_role("button", name="Về trang đầu").click()
    expect(cards).to_have_count(5)
    state["shorter"] = False

    page.goto(base_url + "/search?snapshot_id=" + SID)
    page.get_by_role("radio", name="Có toàn văn", exact=True).check()
    page.get_by_role("textbox", name="Bạn muốn đọc về điều gì?").fill("sách mẫu")
    page.get_by_role("button", name="Tìm sách", exact=True).click()
    expect(cards).to_have_count(1)
    page.get_by_role("link", name="SmartLibAI", exact=True).click()
    expect(cards).to_have_count(20)
    assert not any(path == "/recommend" for path, _, _ in calls)

    cards.first.locator(".book-cover").click()
    expect(page.get_by_role("heading", name="Sách 00", exact=True)).to_be_visible()
    expect(page.get_by_role("button", name="Đọc sách")).to_be_enabled()
    page.get_by_role("button", name="Yêu thích").click()
    expect(page.get_by_role("button", name="Bỏ yêu thích")).to_be_visible()
    page.get_by_role("button", name="Xem gợi ý").click()
    expect(page.locator(".book-grid")).to_have_count(1)
    expect(cards.first).to_have_text("Sách 23")
    expect(cards.nth(1)).to_have_text("Sách 01")
    first_page = cards.get_by_role("link").all_text_contents()
    page.get_by_role("button", name="Trang sau").click()
    expect(cards).to_have_count(5)
    expected_order = [23, 1] + [i for i in range(25) if i not in {1, 23}]
    assert first_page + cards.get_by_role("link").all_text_contents() == [BOOKS[i]["title"] for i in expected_order]

    page.locator("#book-query").fill("sách mẫu")
    page.get_by_role("button", name="Tìm sách").click()
    expect(cards).to_have_count(4)
    expect(cards.first).to_have_text("Sách 02")
    expect(page.get_by_text("Kết quả có thể chưa sát nhu cầu.")).to_be_visible()
    assert calls[-1][2]["filters"] == {}
    page.get_by_role("button", name="Về danh mục").click()
    expect(cards).to_have_count(5)
    page.get_by_role("button", name="Trang trước").click()
    expect(cards.first).to_have_text("Sách 23")
    state["no_candidates"] = True
    page.reload()
    expect(cards.first).to_have_text("Sách 00")

    page.set_viewport_size({"width": 390, "height": 844})
    assert page.locator(".home-book-grid").evaluate("el => getComputedStyle(el).gridTemplateColumns.split(' ').length") == 2
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.close()
    print("PASS HTTP: homepage layout, book detail, fallback, ranked pagination, Search, snapshot, retry, mobile")


def run_demo(browser):
    page = browser.new_page()
    page.goto("http://127.0.0.1:3001/")
    cards = page.locator(".book-grid article")
    expect(cards).to_have_count(20)
    rows = [json.loads(line) for line in
            (Path(__file__).resolve().parents[2] / "data/raw/sample_batch/catalog.jsonl")
            .read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    assert set(cards.get_by_role("link").evaluate_all(
        "links => links.map(link => new URL(link.href).pathname.split('/').pop())"
    )) == {row["book_id"] for row in rows}
    page.close()
    print("PASS demo: 20 catalog tiles with covers or placeholders")


if __name__ == "__main__":
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        run_demo(browser)
        run_http(browser)
        browser.close()
