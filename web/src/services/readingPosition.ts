/** Page bookmarks supplement the existing chapter history; its keys stay unchanged. */
const KEY = 'smartlib_reading_positions_v1';
const id = (value: unknown): value is string => typeof value === 'string' && /^[A-Za-z0-9_-]{1,128}$/.test(value);
const positive = (value: unknown): value is number => Number.isInteger(value) && Number(value) > 0 && Number(value) <= 1_000_000;

export interface ReadingPosition {
  bookId: string;
  chapterId: string;
  snapshotId: string;
  chapterNumber: number;
  chapterCount: number;
  pageNumber: number;
  pageCount: number;
  fontSize: number;
  desktop: boolean;
  viewportWidth: number;
  viewportHeight: number;
  paragraphId?: string;
  paragraphOffset?: number;
}

let memory: ReadingPosition[] = [];
let memoryOnly = false;

function valid(value: unknown): value is ReadingPosition {
  if (!value || typeof value !== 'object') return false;
  const p = value as ReadingPosition;
  return id(p.bookId) && id(p.chapterId) && id(p.snapshotId)
    && [p.chapterNumber, p.chapterCount, p.pageNumber, p.pageCount].every(positive)
    && p.chapterNumber <= p.chapterCount && p.pageNumber <= p.pageCount
    && Number.isInteger(p.fontSize) && p.fontSize >= 16 && p.fontSize <= 28
    && typeof p.desktop === 'boolean' && Number.isFinite(p.viewportWidth) && p.viewportWidth > 0
    && Number.isFinite(p.viewportHeight) && p.viewportHeight > 0
    && (p.paragraphId === undefined || id(p.paragraphId))
    && (p.paragraphOffset === undefined || Number.isInteger(p.paragraphOffset) && p.paragraphOffset >= 0);
}

function readPositions(): ReadingPosition[] {
  if (memoryOnly) return memory;
  try {
    const value: unknown = JSON.parse(localStorage.getItem(KEY) ?? '[]');
    memory = Array.isArray(value) ? value.filter(valid) : [];
  } catch { /* Keep the in-memory bookmark when storage is unavailable. */ }
  return memory;
}

export function readReadingPosition(bookId: string, snapshotId?: string): ReadingPosition | undefined {
  return readPositions().find(p => p.bookId === bookId && (!snapshotId || p.snapshotId === snapshotId));
}

export function saveReadingPosition(position: ReadingPosition): void {
  if (!valid(position)) return;
  memory = [position, ...readPositions().filter(p => p.bookId !== position.bookId || p.snapshotId !== position.snapshotId)];
  try { localStorage.setItem(KEY, JSON.stringify(memory)); memoryOnly = false; }
  catch { memoryOnly = true; }
}
