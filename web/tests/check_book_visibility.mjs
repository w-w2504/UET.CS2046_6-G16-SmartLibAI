import assert from 'node:assert/strict';
import { createServer } from 'vite';
import { fileURLToPath } from 'node:url';

const hiddenId = 'B_37165d46-9270-4848-9ff2-0e683d418e0d';
const hiddenWork = 'W_05508dc9-104f-4994-b7c4-ef642356c31e';
const sid = 'visibility-test';
const session = new Map(), local = new Map();
const storage = values => ({ getItem: key => values.get(key) ?? null,
  setItem: (key, value) => values.set(key, value), removeItem: key => values.delete(key) });
globalThis.sessionStorage = storage(session);
globalThis.localStorage = storage(local);
globalThis.window = { location: new URL(`http://localhost:3000/?snapshot_id=${sid}`) };
let passed = 0;
async function check(name, fn) { await fn(); passed++; console.log(`PASS ${name}`); }
const server = await createServer({ root: fileURLToPath(new URL('../', import.meta.url)), mode: 'test',
  server: { middlewareMode: true }, appType: 'custom' });
try {
  const policy = await server.ssrLoadModule('/src/services/bookVisibility.ts');
  const hidden = { book_id: hiddenId, work_id: hiddenWork, title: 'Hidden fixture' };
  const edition = { ...hidden, book_id: 'OTHER_EDITION' };
  const other = { book_id: 'VISIBLE', work_id: 'VISIBLE_WORK', title: 'Visible fixture', genres: ['tieu_thuyet'] };
  await check('exact book ID without metadata', () => assert.equal(policy.isBookHidden({ book_id: hiddenId }), true));
  await check('another edition of hidden work', () => assert.equal(policy.isBookHidden(edition), true));
  await check('discovered edition guarded by ID', () => assert.equal(policy.isHiddenBookRoute('/books/OTHER_EDITION'), true));
  await check('same genre remains visible', () => assert.equal(policy.isBookHidden(other), false));
  await check('filter preserves order and source', () => {
    const input = [other, hidden, edition, { ...other, book_id: 'SECOND' }];
    const before = structuredClone(input);
    assert.deepEqual(policy.visibleBooks(input).map(b => b.book_id), ['VISIBLE', 'SECOND']);
    assert.deepEqual(input, before);
  });
  await check('detail and reader routes', () => {
    for (const path of [`/books/${hiddenId}`, `/read/${hiddenId}`, `/read/${hiddenId}/CHAPTER`]) {
      assert.equal(policy.isHiddenBookRoute(path), true);
    }
    assert.equal(policy.isHiddenBookRoute('/books/VISIBLE'), false);
  });
  const tab = await server.ssrLoadModule('/src/services/tabStorage.ts');
  const state = { schema_version: 1, snapshot_id: sid, favorite_book_ids: ['VISIBLE', hiddenId],
    seed_book_ids: [hiddenId, 'VISIBLE'], exclude_book_ids: [], filters: { genres: ['tieu_thuyet'] }, query: 'keep query',
    preference_books: { [hiddenId]: hidden, VISIBLE: other }, preference_conflicts: { [hiddenId]: 'Hidden old conflict' },
    list_state: { mode: 'catalog', offset: 20, limit: 20, scroll_y: 90, opened_book_id: hiddenId } };
  const raw = JSON.stringify(state);
  session.set('ai_library_v1', raw);
  await check('stored seed/favorite/conflict view', () => {
    const view = tab.loadTabState();
    assert.deepEqual(view.seed_book_ids, ['VISIBLE']); assert.deepEqual(view.favorite_book_ids, ['VISIBLE']);
    assert.equal(view.preference_books[hiddenId], undefined); assert.equal(view.preference_conflicts[hiddenId], undefined);
    assert.equal(view.list_state.opened_book_id, undefined);
    assert.equal(view.query, state.query); assert.deepEqual(view.filters, state.filters); assert.equal(view.snapshot_id, sid);
  });
  await check('loading never rewrites original storage', () => assert.equal(session.get('ai_library_v1'), raw));
  local.set('smartlib_favorites_v1', JSON.stringify(state));
  await check('persistent favorites also hidden', () => assert.deepEqual(tab.favoriteBookIds(tab.loadTabState()), ['VISIBLE']));
  const library = await server.ssrLoadModule('/src/services/libraryStorage.ts');
  local.set('smartlib_saved_books_v1', JSON.stringify([hiddenId, 'VISIBLE', 'OTHER_EDITION']));
  local.set('smartlib_reading_history_v1', JSON.stringify([hiddenId, 'VISIBLE'].map(bookId => ({ bookId, chapterId: 'C1', chapterTitle: 'Old title' }))));
  await check('saved and reading-history views', () => {
    assert.deepEqual(library.readSavedBookIds(), ['VISIBLE']);
    assert.deepEqual(library.readReadingHistory().map(r => r.bookId), ['VISIBLE']);
  });
  await check('cannot save hidden book', () => assert.throws(() => library.toggleSavedBookId(hiddenId), /khả dụng/));

  let calls = 0;
  const catalog = Array.from({ length: 21 }, (_, i) => ({ book_id: `BOOK_${i}`, work_id: `WORK_${i}`,
    title: `Fixture ${i}`, authors: ['Fixture author'], genres: ['tieu_thuyet'], summary: 'Fixture', has_fulltext: false }));
  catalog.splice(3, 0, { ...catalog[0], ...hidden });
  const hits = [catalog[0], hidden, catalog[1]].map((b, i) => ({ ...b, rank: i+1 }));
  globalThis.fetch = async (input) => {
    calls++;
    const url = new URL(String(input), 'http://localhost:3000');
    let data;
    if (url.pathname === '/api/v1/books') {
      const offset = Number(url.searchParams.get('offset') ?? 0);
      data = { snapshot_id: sid, total: catalog.length, offset, limit: 20, items: catalog.slice(offset, offset+20) };
    } else if (url.pathname === '/api/v1/facets') data = { snapshot_id: sid, genres: [], topics: [] };
    else if (url.pathname.endsWith('/similar') || url.pathname.endsWith('/recommend')) data = { snapshot_id: sid, status: 'ok', message: null, items: hits };
    else data = { snapshot_id: sid, book: hidden };
    return new Response(JSON.stringify({ ...data, request_id: 'fixture-request' }), { status: 200,
      headers: { 'Content-Type': 'application/json', 'X-Request-ID': 'fixture-request' } });
  };
  const api = await server.ssrLoadModule('/src/services/apiClient.ts');
  await check('direct hidden detail blocked before fetch', async () => {
    const before = calls;
    await assert.rejects(api.apiRequest(`/books/${hiddenId}?snapshot_id=${sid}`), /khả dụng/);
    assert.equal(calls, before);
  });
  await check('new edition detail rejected by work metadata', async () => {
    await assert.rejects(api.apiRequest('/books/UNSEEN_EDITION'), /khả dụng/);
  });
  const reader = await server.ssrLoadModule('/src/services/readerClient.ts');
  await check('reader blocked before network or fixture', async () => {
    const before = calls;
    await assert.rejects(reader.getReaderChapters(hiddenId, sid, new AbortController().signal, false), /khả dụng/);
    await assert.rejects(reader.getReaderChapter(hiddenId, 'C1', sid, new AbortController().signal, true), /khả dụng/);
    assert.equal(calls, before);
  });
  const explore = await server.ssrLoadModule('/src/services/exploreCatalog.ts');
  await check('catalog filters after complete pagination', async () => {
    const result = await explore.loadExploreCatalog(sid, new AbortController().signal);
    assert.equal(result.books.length, 21); assert.equal(result.total, 21);
    assert.deepEqual(result.books.map(b => b.book_id), catalog.filter(b => b.book_id !== hiddenId).map(b => b.book_id));
  });
  const rec = await server.ssrLoadModule('/src/services/recommendationClient.ts');
  await check('recommendation filters without re-ranking', async () => {
    const response = await rec.recommendAt({ seed_book_ids: ['BOOK_20'], exclude_book_ids: [], snapshot_id: sid }, false, new AbortController().signal);
    assert.deepEqual(response.items.map(b => b.rank), [1, 3]);
    assert.deepEqual(response.items.map(b => b.book_id), ['BOOK_0', 'BOOK_1']);
    assert.equal(hits.length, 3);
  });
  await check('Similar uses the same display filter', async () => {
    const response = await rec.recommendAt({ seed_book_ids: ['BOOK_20'], exclude_book_ids: [], snapshot_id: sid }, true, new AbortController().signal);
    assert.deepEqual(response.items.map(b => b.book_id), ['BOOK_0', 'BOOK_1']);
  });
  await check('hidden seed rejected before recommend', async () => {
    const before = calls;
    await assert.rejects(rec.recommendAt({ seed_book_ids: [hiddenId], exclude_book_ids: [], snapshot_id: sid }, false, new AbortController().signal), /khả dụng/);
    assert.equal(calls, before);
  });
  const selection = await server.ssrLoadModule('/src/services/preferenceSelection.ts');
  await check('cannot select another edition of hidden work', async () => {
    await assert.rejects(selection.selectPreference({ ...edition, book_id: 'NEW_EDITION' }, sid), /khả dụng/);
  });
  console.log(`${passed} visibility checks passed (Node/Vite with mock fetch; not browser E2E)`);
} finally { await server.close(); }
