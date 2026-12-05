import type { BookDetailResponse, BookSummary, BooksResponse, FacetsResponse } from '../types/api';
import { apiRequest } from './apiClient';
import { visibleBooks } from './bookVisibility';

export type ExploreBook = BookSummary & { topics?: string[]; updated_at?: string };
export interface ExploreCatalog { books: ExploreBook[]; snapshotId: string; total: number; facets: FacetsResponse | null }
const catalogCache = new Map<string, ExploreCatalog>();
const topicCache = new Map<string, ExploreBook[]>();

export async function loadExploreCatalog(snapshot: string | null, signal: AbortSignal): Promise<ExploreCatalog> {
  if (snapshot && catalogCache.has(snapshot)) return catalogCache.get(snapshot)!;
  const page = async (offset: number, sid: string | null) => {
    const params = new URLSearchParams({ offset: String(offset), limit: '20' });
    if (sid) params.set('snapshot_id', sid);
    return (await apiRequest<BooksResponse>(`/books?${params}`, { signal })).data;
  };
  const first = await page(0, snapshot);
  if (!first.snapshot_id || snapshot && first.snapshot_id !== snapshot) throw new Error('Danh mục trả về dữ liệu khác phiên bản đang xem.');
  const pages = new Map<number, BooksResponse>([[0, first]]);
  const validate = (value: BooksResponse, offset: number) => {
    if (value.snapshot_id !== first.snapshot_id || value.total !== first.total || value.offset !== offset
      || !Number.isSafeInteger(value.total) || value.total < 0 || value.total > 100_000 || value.limit !== 20
      || !Array.isArray(value.items) || value.items.length !== Math.min(20, Math.max(0, value.total - offset))
      || value.items.some(book => !book || typeof book.book_id !== 'string' || typeof book.title !== 'string'
        || !Array.isArray(book.authors) || !Array.isArray(book.genres) || typeof book.summary !== 'string')) {
      throw new Error('Danh mục không khớp phiên bản hoặc bị thiếu dữ liệu. Bạn có thể thử lại.');
    }
  };
  validate(first, 0);
  const offsets = Array.from({ length: Math.max(0, Math.ceil(first.total / 20) - 1) }, (_, i) => (i + 1) * 20);
  let cursor = 0;
  await Promise.all(Array.from({ length: Math.min(3, offsets.length) }, async () => {
    while (cursor < offsets.length && !signal.aborted) {
      const offset = offsets[cursor++];
      const value = await page(offset, first.snapshot_id); validate(value, offset); pages.set(offset, value);
    }
  }));
  if (signal.aborted) throw new DOMException('Đã hủy', 'AbortError');
  const books = [...pages].sort(([a], [b]) => a - b).flatMap(([, value]) => value.items);
  if (books.length !== first.total || new Set(books.map(book => book.book_id)).size !== books.length) throw new Error('Danh mục có sách trùng hoặc thiếu trang.');
  let facets: FacetsResponse | null = null;
  try {
    const value = (await apiRequest<FacetsResponse>(`/facets?snapshot_id=${encodeURIComponent(first.snapshot_id)}`, { signal })).data;
    if (value.snapshot_id === first.snapshot_id && Array.isArray(value.genres) && Array.isArray(value.topics)) facets = value;
  } catch { /* The verified catalog can still provide genre/author filters. */ }
  if (signal.aborted) throw new DOMException('Đã hủy', 'AbortError');
  // Validate and assemble all API pages first; filter before UI pagination.
  const visible = visibleBooks(books);
  const result = { books: visible, total: visible.length, snapshotId: first.snapshot_id, facets };
  if (catalogCache.size >= 2) catalogCache.delete(catalogCache.keys().next().value!);
  catalogCache.set(result.snapshotId, result);
  return result;
}

/** Topic membership is absent from BookSummary, so fetch it only on demand. */
export async function loadExploreTopics(catalog: ExploreCatalog, signal: AbortSignal): Promise<ExploreBook[]> {
  const cached = topicCache.get(catalog.snapshotId);
  if (cached) return cached;
  const books = catalog.books.slice();
  let cursor = 0;
  await Promise.all(Array.from({ length: Math.min(4, books.length) }, async () => {
    while (cursor < books.length && !signal.aborted) {
      const index = cursor++, source = books[index];
      const { data } = await apiRequest<BookDetailResponse>(`/books/${encodeURIComponent(source.book_id)}?snapshot_id=${encodeURIComponent(catalog.snapshotId)}`, { signal });
      if (data.snapshot_id !== catalog.snapshotId || data.book.book_id !== source.book_id || !Array.isArray(data.book.topics)) {
        throw new Error('Chủ đề sách không khớp phiên bản đang xem.');
      }
      books[index] = { ...source, topics: data.book.topics };
    }
  }));
  if (signal.aborted) throw new DOMException('Đã hủy', 'AbortError');
  if (topicCache.size >= 2) topicCache.delete(topicCache.keys().next().value!);
  topicCache.set(catalog.snapshotId, books);
  return books;
}
