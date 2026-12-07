import { useEffect, useRef, useState, type ReactNode } from 'react';
import { AnimatePresence, LayoutGroup, motion, useReducedMotion } from 'framer-motion';
import { ArrowRight, Heart } from 'lucide-react';
import { BookCover } from '../components/BookCover';
import { apiRequest } from '../services/apiClient';
import { readReadingHistory, readSavedBookIds, type ReadingEntry } from '../services/libraryStorage';
import { favoriteBookIds, loadTabState } from '../services/tabStorage';
import { removeFavorite } from '../services/preferenceSelection';
import { getSnapshotId, withSnapshot } from '../services/navigation';
import { getReaderChapters } from '../services/readerClient';
import { readReadingPosition, type ReadingPosition } from '../services/readingPosition';
import type { BookDetailResponse } from '../types/api';
import '../styles/bookshelf.css';
import { isBookHidden } from '../services/bookVisibility';

type Navigate = (path: string) => void;
type ShelfKind = 'reading' | 'saved' | 'favorites';
type ShelfItem = { bookId: string; title?: string; history?: ReadingEntry; position?: ReadingPosition };
type ShelfRow = ShelfItem & { detail: BookDetailResponse | null; chapterNumber: number; chapterCount: number };

const shelves = {
  reading: { title: 'Đang đọc', empty: 'Chưa có cuốn sách nào đang đọc.', count: 3 },
  saved: { title: 'Đã lưu', empty: 'Những cuốn sách bạn lưu sẽ ở đây.', count: 5 },
  favorites: { title: 'Yêu thích', empty: 'Chưa có cuốn sách nào trong danh sách yêu thích.', count: 5 },
};

function readShelf(kind: ShelfKind): ShelfItem[] {
  if (kind === 'reading') return readReadingHistory().map(history => {
    const position = readReadingPosition(history.bookId);
    return { bookId: history.bookId, history, position: position?.chapterId === history.chapterId ? position : undefined };
  });
  if (kind === 'saved') return readSavedBookIds().reverse().map(bookId => ({ bookId }));
  const state = loadTabState();
  return favoriteBookIds(state).slice().reverse().map(bookId => ({ bookId, title: state.preference_books?.[bookId]?.title }));
}

function ShelfLink({ path, onNavigate, children, className, label }: {
  path: string; onNavigate: Navigate; children: ReactNode; className?: string; label?: string;
}) {
  return <a href={path} className={className} aria-label={label} onClick={event => {
    if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault(); onNavigate(path);
  }}>{children}</a>;
}

export function BookshelfPage({ search, onNavigate }: { search: string; onNavigate: Navigate }) {
  useEffect(() => {
    const view = new URLSearchParams(search).get('view');
    const kind = view === 'history' ? 'reading' : view;
    if (!kind || !(kind in shelves)) return;
    document.getElementById(`shelf-${kind}`)?.scrollIntoView({ block: 'start' });
  }, [search]);

  return <div className="bookshelf-page app-container">
    <h1>Tủ sách của bạn</h1>
    {(['reading', 'saved', 'favorites'] as const).map(kind => <Shelf key={kind} kind={kind} onNavigate={onNavigate} />)}
  </div>;
}

function Shelf({ kind, onNavigate }: { kind: ShelfKind; onNavigate: Navigate }) {
  const [items, setItems] = useState(() => readShelf(kind));
  const [limit, setLimit] = useState(shelves[kind].count);
  const [attempt, setAttempt] = useState(0);
  const [rows, setRows] = useState<ShelfRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [notice, setNotice] = useState('');
  const list = useRef<HTMLUListElement>(null);
  const reduced = useReducedMotion();

  useEffect(() => {
    const refresh = () => setItems(readShelf(kind));
    window.addEventListener('storage', refresh);
    window.addEventListener('focus', refresh);
    return () => { window.removeEventListener('storage', refresh); window.removeEventListener('focus', refresh); };
  }, [kind]);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    void Promise.all(items.slice(0, limit).map(async item => {
      const snapshot = getSnapshotId() || item.position?.snapshotId;
      let detail: BookDetailResponse | null = null;
      let chapterNumber = item.position?.chapterNumber ?? 0, chapterCount = item.position?.chapterCount ?? 0;
      try {
        const query = snapshot ? `?snapshot_id=${encodeURIComponent(snapshot)}` : '';
        const response = await apiRequest<BookDetailResponse>(`/books/${encodeURIComponent(item.bookId)}${query}`, { signal: controller.signal });
        if (response.data.book.book_id !== item.bookId || snapshot && response.data.snapshot_id !== snapshot) throw new Error('Phiên bản sách không khớp');
        detail = response.data;
      } catch { /* A failed book must not hide other books or shelves. */ }
      if (detail?.book.has_fulltext && item.history) {
        try {
          const toc = await getReaderChapters(item.bookId, detail.snapshot_id, controller.signal, false);
          chapterNumber = toc.items.findIndex(chapter => chapter.chapter_id === item.history?.chapterId) + 1;
          chapterCount = toc.items.length;
        } catch { /* Retain a saved, snapshot-bound position if the TOC is unavailable. */ }
      }
      return { ...item, detail, chapterNumber, chapterCount };
    })).then(result => {
      if (!controller.signal.aborted) {
        setRows(result.filter(row => !isBookHidden(row.detail?.book ?? { book_id: row.bookId })));
        // A fetched detail may reveal another hidden edition for the first time.
        // Remove it from this view too so an empty shelf displays its empty state.
        if (result.some(row => isBookHidden({ book_id: row.bookId }))) {
          setItems(current => current.filter(item => !isBookHidden({ book_id: item.bookId })));
        }
        setLoading(false);
      }
    });
    return () => controller.abort();
  }, [items, limit, attempt]);

  function unfavorite(row: ShelfRow) {
    try {
      removeFavorite(row.bookId);
      const next = items.filter(item => item.bookId !== row.bookId);
      // Keep loaded rows in place while the remaining covers move into the gap.
      setRows(current => current.filter(item => item.bookId !== row.bookId));
      setItems(next);
      setNotice(`Đã bỏ yêu thích ${row.detail?.book.title || row.title || 'sách'}.`);
      const index = items.findIndex(item => item.bookId === row.bookId);
      const target = next[Math.min(index, next.length - 1)]?.bookId;
      requestAnimationFrame(() => {
        const button = target ? list.current?.querySelector<HTMLButtonElement>(`button[data-book-id="${target}"]`) : null;
        (button ?? document.getElementById(`shelf-${kind}-title`))?.focus({ preventScroll: true });
      });
    } catch { setNotice('Chưa bỏ được yêu thích. Bạn có thể thử lại.'); }
  }

  return <section id={`shelf-${kind}`} className={`bookshelf-shelf bookshelf-shelf-${kind}`} aria-labelledby={`shelf-${kind}-title`}>
    <h2 id={`shelf-${kind}-title`} tabIndex={-1}>{shelves[kind].title}</h2>
    <div className="bookshelf-shelf-content" aria-busy={loading && items.length > 0}>
      {!items.length ? <p className="bookshelf-empty">{shelves[kind].empty}{' '}
        <ShelfLink path={withSnapshot('/')} onNavigate={onNavigate}>Khám phá sách <ArrowRight size={14} aria-hidden="true" /></ShelfLink>
      </p> : <>
        {loading && rows.length === 0 && <p className="bookshelf-loading" role="status">Đang tải kệ sách…</p>}
        {rows.some(row => !row.detail) && <div className="bookshelf-notice" role="status">
          Một số sách chưa tải được trong phiên bản này. <button type="button" onClick={() => setAttempt(value => value + 1)}>Thử lại</button>
        </div>}
        <LayoutGroup id={`bookshelf-${kind}`}>
          <ul ref={list} className={kind === 'reading' ? 'bookshelf-reading-list' : 'bookshelf-cover-grid'}>
            <AnimatePresence initial={false} mode="popLayout">
              {rows.map(row => {
                const book = row.detail?.book;
                const title = book?.title || row.title || row.bookId;
                const bookPath = withSnapshot(`/books/${encodeURIComponent(row.bookId)}`, row.detail?.snapshot_id);
                const params = new URLSearchParams();
                if (row.detail) params.set('snapshot_id', row.detail.snapshot_id);
                if (row.position) { params.set('resume', '1'); params.set('page', String(row.position.pageNumber)); }
                const resumePath = `/read/${encodeURIComponent(row.bookId)}/${encodeURIComponent(row.history?.chapterId ?? '')}?${params}`;
                const reading = kind === 'reading';
                const canRead = reading && book?.has_fulltext && !!row.history;
                const progress = row.chapterCount > 0 ? Math.max(0, Math.min(100,
                  ((row.chapterNumber - 1 + (row.position ? (row.position.pageNumber - 1) / row.position.pageCount : 0)) / row.chapterCount) * 100)) : 0;
                return <motion.li key={row.bookId} className={`bookshelf-book${reading ? ' bookshelf-reading-book' : ''}`}
                  layout="position" initial={false} exit={{ opacity: 0 }} transition={{ duration: reduced ? 0 : 0.18 }}>
                  <motion.div className="bookshelf-cover-wrap" whileHover={reduced ? undefined : { y: -4 }} transition={{ duration: 0.18 }}>
                    <ShelfLink path={canRead ? resumePath : bookPath} onNavigate={onNavigate} className="bookshelf-cover-link"
                      label={`${canRead ? 'Đọc tiếp' : 'Xem sách'}: ${title}`}>
                      <BookCover bookId={row.bookId} title={title} coverUrl={book?.cover_url} decorative />
                    </ShelfLink>
                    {kind === 'favorites' && <button type="button" className="bookshelf-heart" data-book-id={row.bookId}
                      aria-label={`Bỏ yêu thích: ${title}`} onClick={() => unfavorite(row)}><Heart size={17} fill="currentColor" aria-hidden="true" /></button>}
                  </motion.div>
                  <div className="bookshelf-book-info">
                    <h3><ShelfLink path={canRead ? resumePath : bookPath} onNavigate={onNavigate}>{title}</ShelfLink></h3>
                    <p className="bookshelf-author">{book?.authors.join(', ') || (book ? 'Chưa có thông tin tác giả' : 'Chưa tải được thông tin sách')}</p>
                    {reading && <div className="bookshelf-reading-actions">
                      <p className="bookshelf-position">{row.chapterNumber > 0 ? `Mục ${row.chapterNumber}/${row.chapterCount}` : row.history?.chapterTitle || 'Mục đang đọc'}
                        {row.position ? ` · Trang ${row.position.pageNumber}` : ' · Chưa lưu trang'}</p>
                      <progress max={100} value={progress} aria-label={`Tiến độ đọc ${title}`} />
                      {canRead && <ShelfLink path={resumePath} onNavigate={onNavigate} className="bookshelf-continue">Đọc tiếp</ShelfLink>}
                    </div>}
                  </div>
                </motion.li>;
              })}
            </AnimatePresence>
          </ul>
        </LayoutGroup>
        {items.length > limit && <button type="button" className="bookshelf-more" disabled={loading}
          onClick={() => setLimit(value => value + shelves[kind].count)}>Xem thêm ({items.length - limit}) <ArrowRight size={14} aria-hidden="true" /></button>}
      </>}
      <span className="sr-only" role="status">{notice}</span>
    </div>
  </section>;
}
