import { isBookHidden, requireVisibleBook } from './bookVisibility';

const SAVED_BOOKS_KEY = 'smartlib_saved_books_v1';
const READING_HISTORY_KEY = 'smartlib_reading_history_v1';

export interface ReadingEntry {
  bookId: string;
  chapterId: string;
  chapterTitle: string;
}

let savedBooks: string[] = [];
let readingHistory: ReadingEntry[] = [];
const memoryOnly = new Set<string>();

function readList<T>(key: string, fallback: T[], valid: (item: unknown) => item is T): T[] {
  if (memoryOnly.has(key)) return fallback;
  try {
    const entries: unknown = JSON.parse(localStorage.getItem(key) ?? '[]');
    return Array.isArray(entries) ? entries.filter(valid) : [];
  } catch {
    return fallback;
  }
}

function writeList<T>(key: string, entries: T[]): void {
  try {
    localStorage.setItem(key, JSON.stringify(entries));
    memoryOnly.delete(key);
  } catch {
    memoryOnly.add(key);
  }
}

const isId = (value: unknown): value is string => typeof value === 'string' && /^[A-Za-z0-9_-]{1,128}$/.test(value);

export function readSavedBookIds(): string[] {
  return [...new Set(readList(SAVED_BOOKS_KEY, savedBooks, isId))].filter(book_id => !isBookHidden({ book_id }));
}

export function toggleSavedBookId(bookId: string): boolean {
  requireVisibleBook({ book_id: bookId });
  const current = readSavedBookIds();
  const exists = current.includes(bookId);
  savedBooks = exists ? current.filter(id => id !== bookId) : [...current, bookId];
  writeList(SAVED_BOOKS_KEY, savedBooks);
  return !exists;
}

function isReadingEntry(value: unknown): value is ReadingEntry {
  return !!value && typeof value === 'object' && 'bookId' in value && isId(value.bookId)
    && 'chapterId' in value && isId(value.chapterId)
    && 'chapterTitle' in value && typeof value.chapterTitle === 'string';
}

export function readReadingHistory(): ReadingEntry[] {
  return readList(READING_HISTORY_KEY, readingHistory, isReadingEntry).filter(entry => !isBookHidden({ book_id: entry.bookId }));
}

export function recordReading(entry: ReadingEntry): void {
  requireVisibleBook({ book_id: entry.bookId });
  readingHistory = [entry, ...readReadingHistory().filter(previous => previous.bookId !== entry.bookId)];
  writeList(READING_HISTORY_KEY, readingHistory);
}
