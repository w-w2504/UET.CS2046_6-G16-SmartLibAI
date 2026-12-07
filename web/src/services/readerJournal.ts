import { useCallback, useEffect, useState } from 'react';

export const HIGHLIGHT_COLORS = { yellow: '#FEF08A', green: '#BBF7D0', pink: '#FBCFE8', blue: '#BAE6FD' } as const;
export type HighlightColor = keyof typeof HIGHLIGHT_COLORS;
export interface TextSegment { paragraphId: string; start: number; end: number; quote: string }
export interface ReaderAnnotation {
  id: string; bookId: string; chapterId: string; snapshotId: string;
  segments: TextSegment[]; color: HighlightColor; note: string;
}
export interface ReaderBookmark {
  id: string; bookId: string; chapterId: string; snapshotId: string; pageNumber: number;
  paragraphId?: string;
}
const ANNOTATIONS = 'smartlib_reader_annotations_v1';
const BOOKMARKS = 'smartlib_reader_bookmarks_v1';
const memory = new Map<string, unknown[]>();
const memoryOnly = new Set<string>();
const identifier = (value: unknown): value is string => typeof value === 'string' && /^[A-Za-z0-9_-]{1,128}$/.test(value);
const object = (value: unknown): value is Record<string, unknown> => !!value && typeof value === 'object';
const scope = (value: Record<string, unknown>) => ['id', 'bookId', 'chapterId', 'snapshotId'].every(key => identifier(value[key]));
const segment = (value: unknown): value is TextSegment => object(value) && identifier(value.paragraphId)
  && Number.isInteger(value.start) && Number(value.start) >= 0 && Number.isInteger(value.end) && Number(value.end) > Number(value.start)
  && typeof value.quote === 'string' && value.quote.length === Number(value.end) - Number(value.start);
const annotation = (value: unknown): value is ReaderAnnotation => object(value) && scope(value)
  && Array.isArray(value.segments) && value.segments.length > 0 && value.segments.every(segment)
  && typeof value.color === 'string' && Object.prototype.hasOwnProperty.call(HIGHLIGHT_COLORS, value.color)
  && typeof value.note === 'string' && value.note.length <= 1000;
const bookmark = (value: unknown): value is ReaderBookmark => object(value) && scope(value)
  && Number.isInteger(value.pageNumber) && Number(value.pageNumber) > 0
  && (value.paragraphId === undefined || identifier(value.paragraphId));

function read<T>(key: string, valid: (value: unknown) => value is T): T[] {
  if (!memoryOnly.has(key)) {
    try {
      const value: unknown = JSON.parse(localStorage.getItem(key) ?? '[]');
      memory.set(key, Array.isArray(value) ? value.filter(valid) : []);
    } catch { /* Storage can be blocked; keep this session's entries. */ }
  }
  return (memory.get(key) ?? []).filter(valid);
}
function write<T>(key: string, values: T[]): boolean {
  memory.set(key, values);
  let persisted = true;
  try { localStorage.setItem(key, JSON.stringify(values)); memoryOnly.delete(key); }
  catch { memoryOnly.add(key); persisted = false; }
  window.dispatchEvent(new Event('smartlib-reader-journal'));
  return persisted;
}
export const overlaps = (a: TextSegment[], b: TextSegment[]) => a.some(x => b.some(y =>
  x.paragraphId === y.paragraphId && x.start < y.end && x.end > y.start));

export function useReaderJournal(bookId: string, chapterId: string | undefined, snapshotId: string | undefined) {
  const [revision, setRevision] = useState(0);
  const [notice, setNotice] = useState('');
  useEffect(() => {
    const refresh = () => setRevision(value => value + 1);
    window.addEventListener('storage', refresh); window.addEventListener('smartlib-reader-journal', refresh);
    return () => { window.removeEventListener('storage', refresh); window.removeEventListener('smartlib-reader-journal', refresh); };
  }, []);
  const inScope = useCallback((value: {bookId: string; chapterId: string; snapshotId: string}) =>
    value.bookId === bookId && value.chapterId === chapterId && value.snapshotId === snapshotId, [bookId, chapterId, snapshotId]);
  const checkPersistence = (persisted: boolean) => setNotice(persisted ? '' : 'Không thể lưu trên trình duyệt. Đánh dấu được giữ trong phiên đọc này.');
  const annotations = read(ANNOTATIONS, annotation).filter(inScope);
  const bookmarks = read(BOOKMARKS, bookmark).filter(inScope);
  void revision;
  return { annotations, bookmarks, notice,
    saveAnnotation(segments: TextSegment[], color: HighlightColor, note: string, existingId?: string) {
      if (!chapterId || !snapshotId) return;
      const current = read(ANNOTATIONS, annotation);
      const value: ReaderAnnotation = { id: existingId ?? crypto.randomUUID(), bookId, chapterId, snapshotId, segments, color, note: note.slice(0, 1000) };
      checkPersistence(write(ANNOTATIONS, [...current.filter(item => !inScope(item) || item.id !== existingId && !overlaps(item.segments, segments)), value]));
      return value.id;
    },
    deleteAnnotation(segments: TextSegment[], existingId?: string) {
      checkPersistence(write(ANNOTATIONS, read(ANNOTATIONS, annotation).filter(item => !inScope(item)
        || (existingId ? item.id !== existingId : !overlaps(item.segments, segments)))));
    },
    toggleBookmark(pageNumber: number, paragraphId?: string) {
      if (!chapterId || !snapshotId) return;
      const values = read(BOOKMARKS, bookmark);
      const found = values.find(item => inScope(item) && item.pageNumber === pageNumber);
      checkPersistence(write(BOOKMARKS, found ? values.filter(item => item.id !== found.id) :
        [...values, { id: crypto.randomUUID(), bookId, chapterId, snapshotId, pageNumber, paragraphId }]));
    },
  };
}
