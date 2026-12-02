import type { BookSummary, BooksResponse } from '../types/api';
import { apiRequest } from './apiClient';

export async function getCatalog(offset: number, snapshot?: string | null) {
  const params = new URLSearchParams({ limit: '20', offset: String(offset) });
  if (snapshot) params.set('snapshot_id', snapshot);
  return (await apiRequest<BooksResponse>(`/books?${params}`)).data;
}

export async function rankCatalogPage(page: BooksResponse, ranked: BookSummary[],
  loadPage: (offset: number) => Promise<BooksResponse>) {
  if (!ranked.length || page.offset >= page.total) return page.items;

  // Move recommended editions to the front, keeping the order of all other editions.
  const promoted = new Set(ranked.map(book => book.book_id));
  const size = Math.min(page.limit, page.total - page.offset);
  const items = ranked.slice(page.offset, page.offset + size);
  let toSkip = Math.max(0, page.offset - ranked.length);

  for (let offset = 0; items.length < size && offset < page.total; offset += page.limit) {
    const current = offset === page.offset ? page : await loadPage(offset);
    if (current.snapshot_id !== page.snapshot_id || current.total !== page.total || current.offset !== offset) {
      throw new Error('Danh mục không khớp phiên bản hoặc phân trang.');
    }
    for (const book of current.items) {
      if (promoted.has(book.book_id)) continue;
      if (toSkip > 0) toSkip--;
      else items.push(book);
      if (items.length === size) break;
    }
  }
  return items.length === size ? items : page.items;
}
