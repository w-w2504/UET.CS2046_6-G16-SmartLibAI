import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { createServer } from 'vite';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';

const values = new Map();
function mockWindow(path) {
  const url = new URL(path, 'http://localhost:3000');
  return {
    location: { pathname: url.pathname, search: url.search, origin: url.origin, href: url.href },
    matchMedia: () => ({ matches: true }),
  };
}
globalThis.sessionStorage = {
  getItem: key => values.get(key) ?? null,
  setItem: (key, value) => values.set(key, value),
  removeItem: key => values.delete(key),
};
const server = await createServer({ root: fileURLToPath(new URL('../', import.meta.url)), mode: 'demo', server: { middlewareMode: true }, appType: 'custom' });
try {
  const { demoRequest, demoResponse, scenarioKey, isDemo } = await server.ssrLoadModule('/src/services/demo.ts');
  const { parseCatalog } = await server.ssrLoadModule('/src/services/catalogParser.ts');
  const { loadC02Catalog } = await server.ssrLoadModule('/src/services/c02Catalog.ts');
  const raw = await readFile(new URL('../../data/raw/sample_batch/catalog.jsonl', import.meta.url), 'utf8');
  const rows = raw.trim().split(/\r?\n/).map(line => JSON.parse(line));
  const data = loadC02Catalog();
  assert.equal(isDemo, true);
  assert.equal(data.books.length, rows.length);
  assert.equal((await demoRequest('/books')).total, rows.length);
  const { apiRequest } = await server.ssrLoadModule('/src/services/apiClient.ts');
  const traced = await apiRequest('/books');
  assert.equal(traced.requestId, traced.data.request_id);
  const qaFixturePath = new URL('../src/fixtures/generated/qa.json', import.meta.url);
  const cases = JSON.parse(await readFile(qaFixturePath, 'utf8'));
  const binding = cases.answered.citations[0];
  for (const [status, fixture] of Object.entries(cases)) {
    const qa = demoResponse(data, '/qa', {
      body: JSON.stringify({ book_id: binding.book_id, snapshot_id: binding.snapshot_id }),
    }, status);
    assert.notEqual(qa.request_id, fixture.request_id);
    assert.deepEqual({ ...qa, request_id: fixture.request_id }, fixture);
  }
  const seedId = encodeURIComponent(rows[0].book_id);
  const noSimilar = demoResponse(data, `/books/${seedId}/similar?has_fulltext=true`);
  assert.equal(noSimilar.status, 'no_candidates');
  for (const row of rows) {
    const book = (await demoRequest('/books/' + row.book_id)).book;
    assert.equal(book.title, row.title);
    assert.deepEqual(book.authors, row.authors);
    assert.equal(book.summary, row.summary);
    assert.deepEqual(book.sources.map(s => s.rights_status), row.sources.map(s => s.rights_status));
    assert.deepEqual(book.sources.map(s => s.reviewed_at), row.sources.map(s => s.reviewed_at ?? null));
    assert.deepEqual(book.sources.map(s => s.source_url), row.sources.map(s => s.source_url));
  }
  // C02 hiện chỉ có metadata, không được tự tạo chương/toàn văn.
  assert.equal(data.chapters.length, 0);
  assert.ok(data.books.every(book => !book.has_fulltext));
  assert.equal((await demoRequest('/books?has_fulltext=true')).total, 0);
  const chapterEndpoint = '/books/' + rows[0].book_id + '/chapters';
  const chapterText = await readFile(new URL('../../data/raw/sample_batch/chapters.jsonl', import.meta.url), 'utf8')
    .catch(error => { if (error.code === 'ENOENT') return ''; throw error; });
  const ids = new Set(rows.map(row => row.book_id));
  const chapterLines = chapterText.replace(/^\uFEFF/, '').split(/\r?\n/);
  const orphanLine = chapterLines.findIndex(line => line.trim() && !ids.has(JSON.parse(line).book_id));
  if (orphanLine >= 0) {
    const { book_id } = JSON.parse(chapterLines[orphanLine]);
    await assert.rejects(() => demoRequest(chapterEndpoint), {
      message: `chapters.jsonl, dòng ${orphanLine + 1}: Không có sách ${book_id} trong catalog.`,
    });
  } else {
    assert.equal((await demoRequest(chapterEndpoint)).items.length, 0);
  }

  // Kiểm tra render route Reader trong layout App mà không cần dữ liệu chương.
  const { App } = await server.ssrLoadModule('/src/App.tsx');
  const { BookCard } = await server.ssrLoadModule('/src/components/BookCard.tsx');
  const originalWindow = globalThis.window;
  try {
    for (const path of ['/read/SLB_B0001/chuong-minh-hoa', '/read/sach-minh-hoa/chuong-khac', '/read/SLB_B0001']) {
      globalThis.window = mockWindow(path);
      const html = renderToStaticMarkup(createElement(App));
      assert.ok(html.includes('reader-topbar') && html.includes('Quay lại sách') && html.includes('Libby'));
      assert.ok(html.includes('reader-hardcover') && html.includes('reader-toc-toggle') && html.includes('reader-chapter-navigation'));
      assert.ok(html.includes('Đang tải mục lục'));
      assert.ok(html.includes('<header') && html.includes('<main'));
      assert.ok(!html.includes('class="app-header"'));
      assert.ok(html.includes('main-content') && html.includes('skip-link'));
      assert.ok(!html.includes('<textarea'));
    }
    globalThis.window = mockWindow('/read/B_reader_fixture/H_reader_1?reader_fixture=1&snapshot_id=reader-fixture-v1');
    const fixtureHtml = renderToStaticMarkup(createElement(App));
    assert.ok(fixtureHtml.includes('Dữ liệu mẫu phát triển'));
    assert.ok(fixtureHtml.includes('reader-fixture-v1'));
    for (const [path, label] of [['/', 'Khám phá thư viện'], ['/library', 'Tủ sách của bạn'], ['/search', 'Tìm cuốn sách phù hợp'], ['/books/' + rows[0].book_id, 'Đang tải thông tin sách'], ['/recommendations', '404'], ['/recommendations?similar=' + rows[0].book_id, '404']]) {
      globalThis.window = mockWindow(path);
      assert.ok(renderToStaticMarkup(createElement(App)).includes(label));
    }
    globalThis.window = mockWindow('/read//chapter');
    assert.ok(renderToStaticMarkup(createElement(App)).includes('404'));
    for (const book of data.books) {
      const html = renderToStaticMarkup(createElement(BookCard, { book, onNavigate: () => {} }));
      assert.ok(html.includes('Chỉ có thông tin sách'));
      assert.match(html, /<button[^>]*disabled=""[^>]*>Đọc sách<\/button>/);
    }
  } finally { globalThis.window = originalWindow; }

  // Mô phỏng thêm sách mà không sửa component hay dữ liệu gốc.
  const added = { ...rows[0], book_id: 'TEST_NEW_BOOK', work_id: 'TEST_NEW_WORK', title: 'New catalog entry' };
  const expanded = parseCatalog(raw + '\n' + JSON.stringify(added));
  const first = demoResponse(expanded, '/books?offset=0&limit=20');
  const second = demoResponse(expanded, '/books?offset=20&limit=20');
  assert.equal(first.items.length, 20);
  assert.equal(second.total, rows.length + 1);
  assert.equal(second.items.length, 1);
  const actualIds = [...first.items, ...second.items].map(book => book.book_id);
  assert.equal(new Set(actualIds).size, 21);
  const collator = new Intl.Collator('vi-VN', { sensitivity: 'accent', ignorePunctuation: false, numeric: false });
  const expectedIds = [...rows, added].sort((a, b) =>
    collator.compare(a.title, b.title) || (a.book_id < b.book_id ? -1 : a.book_id > b.book_id ? 1 : 0)
  ).map(book => book.book_id);
  assert.deepEqual(actualIds, expectedIds);
  assert.equal(demoResponse(expanded, '/books/' + added.book_id).book.title, added.title);
  const newSearch = demoResponse(expanded, '/search', { body: JSON.stringify({ q: added.title }) });
  assert.deepEqual(Object.keys(newSearch).sort(), ['items', 'message', 'request_id', 'snapshot_id', 'status']);
  assert.equal(newSearch.items[0].rank, 1);
  assert.match(newSearch.request_id, /^[0-9a-f-]{14}4[0-9a-f-]{21}$/);
  const weakSearch = demoResponse(expanded, '/search', { body: JSON.stringify({ q: added.title }) }, 'weak_match');
  assert.equal(weakSearch.status, 'weak_match');
  assert.equal(weakSearch.message, 'Kết quả có thể chưa sát nhu cầu');
  assert.equal(newSearch.items[0].book_id, added.book_id);

  const seed = data.books[0], hidden = data.books[1];
  const editions = parseCatalog(raw + '\n' + JSON.stringify({ ...rows[0], book_id: 'TEST_OTHER_EDITION' }));
  const rec = demoResponse(editions, '/recommend', { body: JSON.stringify({ seed_book_ids: [seed.book_id], exclude_book_ids: [hidden.book_id], k: 3 }) });
  assert.equal(rec.items.length, 3);
  assert.ok(rec.items.every(book => book.work_id !== seed.work_id && book.work_id !== hidden.work_id));
  assert.throws(() => demoResponse(data, '/recommend', { body: JSON.stringify({ seed_book_ids: ['missing'] }) }));
  assert.throws(() => parseCatalog(raw + '\n' + JSON.stringify(rows[0])), /book_id/);
  assert.throws(() => parseCatalog('{"title":'), /catalog.jsonl/);
  assert.throws(() => parseCatalog(JSON.stringify({ ...added, authors: 'wrong' })), /authors/);

  // Toàn văn tương lai chỉ mở khi có cả quyền đã duyệt và chương thật.
  const approved = { ...added, fulltext_approved: true, sources: [...added.sources, { ...added.sources[0], source_id: 'TEST_FULLTEXT', content_type: 'fulltext', rights_status: 'approved' }] };
  const chapter = { book_id: added.book_id, chapter_id: 'TEST_CHAPTER', order_no: 1, title: 'Test chapter', paragraphs: ['Text supplied by a test fixture.', 'Điê\u0300u kiện 🌿.'] };
  assert.equal(parseCatalog(JSON.stringify(approved)).books[0].has_fulltext, false);
  assert.equal(parseCatalog(JSON.stringify(added), JSON.stringify(chapter)).chapters.length, 0);
  const full = parseCatalog(JSON.stringify(approved), JSON.stringify(chapter));
  assert.equal(full.books[0].has_fulltext, true);
  const toc = demoResponse(full, '/books/' + added.book_id + '/chapters');
  assert.equal(toc.book_id, added.book_id);
  assert.equal(toc.items[0].chapter_id, chapter.chapter_id);
  const detail = demoResponse(full, '/chapters/TEST_CHAPTER');
  assert.equal(detail.highlight, null);
  assert.equal(detail.chapter.book_id, added.book_id);
  assert.equal(detail.chapter.text, chapter.paragraphs.map(text => text.normalize('NFC')).join('\n\n'));
  assert.equal(detail.chapter.paragraphs[0].text, chapter.paragraphs[0]);
  assert.ok(!Object.hasOwn(detail, 'paragraphs') && !Object.hasOwn(detail, 'text'));
  for (const paragraph of detail.chapter.paragraphs) {
    assert.equal(Array.from(detail.chapter.text).slice(paragraph.char_start, paragraph.char_end).join(''), paragraph.text);
  }

  await assert.rejects(demoRequest('/books/missing'));
  values.set(scenarioKey, 'empty');
  assert.equal((await demoRequest('/books')).items.length, 0);
  values.set(scenarioKey, 'error');
  await assert.rejects(demoRequest('/books'));
  assert.equal((await demoRequest('/health')).rag_ready, false);
  values.set(scenarioKey, 'normal');
  const storage = await server.ssrLoadModule('/src/services/tabStorage.ts');
  values.set('ai_library_v1', 'real-session-preserved');
  storage.saveTabState({ seed_book_ids: [seed.book_id] });
  assert.equal(values.get('ai_library_v1'), 'real-session-preserved');
  assert.equal(storage.loadTabState().seed_book_ids[0], seed.book_id);
  const catalogFilters = { authors: seed.authors };
  const catalogList = { mode: 'catalog', offset: 20, limit: 20, scroll_y: 120 };
  storage.saveTabState({ filters: catalogFilters, list_state: catalogList });
  storage.saveTabState({ query: 'sách mẫu', search_filters: { has_fulltext: true } });
  const mergedState = storage.loadTabState();
  assert.deepEqual(mergedState.filters, catalogFilters);
  assert.deepEqual(mergedState.list_state, catalogList);
  assert.deepEqual(mergedState.search_filters, { has_fulltext: true });
  const navigation = await server.ssrLoadModule('/src/services/navigation.ts');
  storage.saveTabState({ snapshot_id: 'stored-version' });
  assert.equal(navigation.withSnapshot('/books/SLB_B0001'), '/books/SLB_B0001?snapshot_id=stored-version');
  assert.equal(navigation.withSnapshot('/read/book/chapter?chunk_id=x', 'url-version'), '/read/book/chapter?chunk_id=x&snapshot_id=url-version');
  assert.equal(navigation.withSnapshot('/books/id?snapshot_id=explicit', 'other'), '/books/id?snapshot_id=explicit');
  globalThis.window = mockWindow('/?snapshot_id=linked-version');
  assert.equal(navigation.getSnapshotId(), 'linked-version');
  globalThis.window = undefined;
  const { ErrorState } = await server.ssrLoadModule('/src/components/ui.tsx');
  let retries = 0;
  const errorElement = ErrorState({ onRetry: () => retries++ });
  errorElement.props.children.find(child => child?.props?.onClick).props.onClick();
  assert.equal(retries, 1);
  const valid = JSON.parse(values.get('ai_library_demo_c02_v1'));
  values.set('ai_library_demo_c02_v1', JSON.stringify({ ...valid, seed_book_ids: null }));
  assert.deepEqual(storage.loadTabState().seed_book_ids, []);
  assert.ok(storage.getStorageNotice());
  const originalSet = globalThis.sessionStorage.setItem;
  globalThis.sessionStorage.setItem = () => { throw new Error('storage unavailable (test)'); };
  storage.saveTabState({ seed_book_ids: [seed.book_id] });
  assert.equal(storage.loadTabState().seed_book_ids[0], seed.book_id);
  globalThis.sessionStorage.setItem = originalSet;
  console.log('PASS: snapshot links/URL priority, ErrorState onRetry callback, invalid storage recovery and in-memory fallback.');
  values.set(scenarioKey, 'slow');
  const start = performance.now();
  await demoRequest('/books');
  assert.ok(performance.now() - start >= 2400);
  console.log('PASS: ' + rows.length + ' C02 records, C18 Reader routes/shared layout, nested chapter contract, disabled Read buttons, source rights, new book/page 2/search/detail, work deduplication, JSONL validation, fulltext gating, empty/error/slow states, storage isolation.');
} finally { await server.close(); }
