import type { BookSummary } from '../types/api';
import { bookAt, catalogBooksAt, facetsAt } from './recommendationClient';
import { favoriteBookIds, loadTabState, saveFavorites } from './tabStorage';
import { requireVisibleBook } from './bookVisibility';

function summary(book: Pick<BookSummary, 'book_id' | 'work_id' | 'title'>) {
  return { book_id: book.book_id, work_id: book.work_id, title: book.title };
}

export async function selectPreference(book: Pick<BookSummary, 'book_id' | 'work_id' | 'title'>,
  snapshot: string, signal?: AbortSignal) {
  requireVisibleBook(book);
  const state = loadTabState();
  if (state.snapshot_id && state.snapshot_id !== snapshot && (state.seed_book_ids.length || state.exclude_book_ids.length)) {
    throw new Error('Sở thích đã lưu thuộc phiên bản khác. Hãy chuyển bộ dữ liệu chủ động trước khi dùng sách này.');
  }
  const cache = state.snapshot_id === snapshot ? { ...state.preference_books } : {};
  const favorites = favoriteBookIds(state);
  for (const id of favorites) {
    if (!cache[id]) cache[id] = summary(await bookAt(id, snapshot, signal));
  }
  if (favorites.some(id => id !== book.book_id && cache[id].work_id === book.work_id)) {
    throw new Error('Tác phẩm này đã có trong danh sách yêu thích.');
  }
  if (signal?.aborted) throw new DOMException('Đã hủy chọn sách', 'AbortError');
  const latest = loadTabState();
  if (JSON.stringify(favoriteBookIds(latest)) !== JSON.stringify(favorites) || latest.snapshot_id !== state.snapshot_id) {
    throw new Error('Lựa chọn vừa thay đổi. Hãy kiểm tra và chọn lại.');
  }
  cache[book.book_id] = summary(book);
  saveFavorites(favorites.includes(book.book_id) ? favorites : [...favorites, book.book_id], {
    snapshot_id: snapshot,
    preference_books: { ...latest.preference_books, ...cache },
  });
}

export function removeFavorite(bookId: string, removeFromExcludes = false): void {
  const state = loadTabState();
  const conflicts = { ...state.preference_conflicts };
  delete conflicts[bookId];
  saveFavorites(favoriteBookIds(state).filter(id => id !== bookId), {
    preference_conflicts: conflicts,
    exclude_book_ids: removeFromExcludes ? state.exclude_book_ids.filter(id => id !== bookId) : state.exclude_book_ids,
  });
}

export async function migratePreferences(snapshot: string, signal?: AbortSignal) {
  const state = loadTabState();
  await facetsAt(snapshot, signal); // Validate target snapshot before treating ID 404 as missing.
  const cache: NonNullable<typeof state.preference_books> = {};
  const conflicts: Record<string, string> = {};
  const favorites = favoriteBookIds(state);
  const ids = [...new Set([...favorites, ...state.exclude_book_ids])];
  const catalog = ids.length > 8 ? await catalogBooksAt(snapshot, signal) : new Map<string, BookSummary>();
  if (ids.length <= 8) {
    for (let offset = 0; offset < ids.length; offset += 4) {
      await Promise.all(ids.slice(offset, offset + 4).map(async id => {
        try {
          catalog.set(id, await bookAt(id, snapshot, signal));
        } catch (error) {
          if (!(error && typeof error === 'object' && 'code' in error && error.code === 'resource_not_found')) throw error;
        }
      }));
    }
    if (catalog.size !== ids.length) await facetsAt(snapshot, signal);
  }
  for (const id of ids) {
      const book = catalog.get(id);
      if (!book) { conflicts[id] = 'ID không có trong bộ dữ liệu mới.'; continue; }
      cache[id] = summary(book);
      if (!state.preference_books?.[id]) conflicts[id] = 'Chưa xác minh được quan hệ tác phẩm của lựa chọn cũ. Hãy bỏ rồi chọn lại.';
      else if (state.preference_books[id].work_id !== book.work_id) conflicts[id] = 'Quan hệ tác phẩm đã thay đổi. Hãy bỏ rồi chọn lại.';
  }
  const seedWorks = new Set<string>();
  for (const id of favorites.slice().reverse()) {
    if (!cache[id]) continue;
    if (seedWorks.has(cache[id].work_id)) conflicts[id] = 'Nhiều lựa chọn thuộc cùng tác phẩm.';
    seedWorks.add(cache[id].work_id);
  }
  for (const id of state.exclude_book_ids) {
    if (cache[id] && seedWorks.has(cache[id].work_id)) conflicts[id] = 'Tác phẩm vừa được chọn vừa bị ẩn.';
  }
  if (signal?.aborted) throw new DOMException('Đã hủy', 'AbortError');
  const latest = loadTabState();
  if (latest.snapshot_id !== state.snapshot_id || JSON.stringify(favoriteBookIds(latest)) !== JSON.stringify(favorites)
    || JSON.stringify(latest.exclude_book_ids) !== JSON.stringify(state.exclude_book_ids)) {
    throw new Error('Lựa chọn vừa thay đổi. Hãy kiểm tra và thử lại.');
  }
  saveFavorites(favorites, { snapshot_id: snapshot, preference_books: cache, preference_conflicts: conflicts });
}
