/** Presentation-only policy. The API and immutable snapshots remain unchanged. */
const hiddenWorks = new Set(['W_05508dc9-104f-4994-b7c4-ef642356c31e']);
// IDs also cover routes/history entries that do not carry work_id.
const hiddenBooks = new Set(['B_37165d46-9270-4848-9ff2-0e683d418e0d']);

export type BookIdentity = { book_id?: string; work_id?: string };

export function isBookHidden(book: BookIdentity): boolean {
  if (book.work_id && hiddenWorks.has(book.work_id)) {
    // Remember discovered editions for ID-only routes/history in this tab.
    if (book.book_id) hiddenBooks.add(book.book_id);
    return true;
  }
  return !!book.book_id && hiddenBooks.has(book.book_id);
}

export function visibleBooks<T extends BookIdentity>(books: readonly T[]): T[] {
  return books.filter(book => !isBookHidden(book));
}

export function requireVisibleBook(book: BookIdentity): void {
  if (isBookHidden(book)) throw new Error('Sách không khả dụng trên bản demo này.');
}

export function isHiddenBookRoute(pathname: string): boolean {
  const route = pathname.match(/^\/(?:books|read)\/([^/]+)(?:\/|$)/);
  if (!route) return false;
  try { return isBookHidden({ book_id: decodeURIComponent(route[1]) }); }
  catch { return false; }
}
