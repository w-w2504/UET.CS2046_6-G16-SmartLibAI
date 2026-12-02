import { useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import { motion } from 'framer-motion';
import { BookCover } from '../components/BookCover';
import { Button, EmptyState, LoadingState } from '../components/ui';
import { apiRequest } from '../services/apiClient';
import { readReadingHistory, readSavedBookIds } from '../services/libraryStorage';
import type { ReadingEntry } from '../services/libraryStorage';
import { withSnapshot } from '../services/navigation';
import { favoriteBookIds, loadTabState } from '../services/tabStorage';
import type { BookDetailResponse } from '../types/api';

const views = {
  saved: { label: 'Đã lưu', empty: 'Bạn chưa lưu sách nào' },
  favorites: { label: 'Yêu thích', empty: 'Bạn chưa có sách yêu thích' },
  history: { label: 'Lịch sử đọc', empty: 'Bạn chưa đọc sách nào' },
} as const;

type View = keyof typeof views;
type Navigate = (path: string) => void;
type LibraryItem = { bookId: string; title?: string; progress?: ReadingEntry };
type LibraryRow = LibraryItem & { detail: BookDetailResponse | null };

const pageSize = 10;

function readItems(view: View): LibraryItem[] {
  if (view === 'history') return readReadingHistory().map(progress => ({ bookId: progress.bookId, progress }));
  if (view === 'saved') return readSavedBookIds().reverse().map(bookId => ({ bookId }));
  const state = loadTabState();
  return [...favoriteBookIds(state)].reverse().map(bookId => ({ bookId, title: state.preference_books?.[bookId]?.title }));
}

function LibraryLink({ path, onNavigate, active, className, children }: {
  path: string;
  onNavigate: Navigate;
  active?: boolean;
  className?: string;
  children: ReactNode;
}) {
  return <a href={path} className={className} aria-current={active ? 'page' : undefined} onClick={event => {
    if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (!active) onNavigate(path);
  }}>{children}</a>;
}

export function LibraryPage({ search, onNavigate }: { search: string; onNavigate: Navigate }) {
  const requestedView = new URLSearchParams(search).get('view');
  const view = requestedView === 'history' || requestedView === 'favorites' ? requestedView : 'saved';
  return <motion.div className="app-container page library-page"
    initial={{ opacity: 0 }} animate={{ opacity: 1, transition: { duration: 0.2 } }}
    exit={{ opacity: 0, transition: { duration: 0.15 } }}>
    <h1>Tủ sách của tôi</h1>
    <nav className="library-views" aria-label="Danh sách trong tủ sách">
      {(Object.keys(views) as View[]).map(id => <LibraryLink key={id}
        path={withSnapshot(`/library?view=${id}`)} onNavigate={onNavigate} active={id === view}
        className={`btn ${id === view ? 'btn-primary' : 'btn-outline'}`}>
        {views[id].label}
      </LibraryLink>)}
    </nav>
    <LibraryCollection key={search} view={view} onNavigate={onNavigate} />
  </motion.div>;
}

function LibraryCollection({ view, onNavigate }: { view: View; onNavigate: Navigate }) {
  const [items] = useState(() => readItems(view));
  const [offset, setOffset] = useState(0);
  const [attempt, setAttempt] = useState(0);
  const [rows, setRows] = useState<LibraryRow[] | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    void Promise.all(items.slice(offset, offset + pageSize).map(async item => {
      try {
        const { data } = await apiRequest<BookDetailResponse>(`/books/${encodeURIComponent(item.bookId)}`, { signal: controller.signal });
        return { ...item, detail: data };
      } catch {
        return { ...item, detail: null };
      }
    })).then(result => {
      if (!controller.signal.aborted) setRows(result);
    });
    return () => controller.abort();
  }, [items, offset, attempt]);

  function changePage(nextOffset: number) {
    setRows(null);
    setOffset(nextOffset);
  }

  return <section aria-label={views[view].label}>
    {!items.length ? <EmptyState title={views[view].empty}
      action={<Button variant="outline" onClick={() => onNavigate('/')}>Khám phá sách</Button>} />
      : !rows ? <LoadingState /> : <>
        {rows.some(row => !row.detail) && <div className="alert alert-warning library-notice" role="status">
          Một số sách chưa tải được trong phiên bản này.
          <Button variant="outline" onClick={() => { setRows(null); setAttempt(value => value + 1); }}>Thử lại</Button>
        </div>}
        <ul className="library-list">
          {rows.map(({ bookId, title, progress, detail }) => {
            const displayTitle = detail?.book.title ?? title ?? bookId;
            const bookPath = `/books/${encodeURIComponent(bookId)}`;
            return <li className="card library-row" key={bookId}>
              <BookCover coverUrl={detail?.book.cover_url} title={displayTitle} decorative className="library-cover" />
              <div>
                <h2>{detail ? <LibraryLink path={withSnapshot(bookPath, detail.snapshot_id)} onNavigate={onNavigate}>
                  {displayTitle}
                </LibraryLink> : displayTitle}</h2>
                {progress && <p className="muted">{progress.chapterTitle}</p>}
              </div>
              {progress && detail?.book.has_fulltext && <LibraryLink
                path={withSnapshot(`/read/${encodeURIComponent(bookId)}/${encodeURIComponent(progress.chapterId)}`, detail.snapshot_id)}
                onNavigate={onNavigate} className="btn btn-outline">Đọc tiếp</LibraryLink>}
            </li>;
          })}
        </ul>
        {items.length > pageSize && <nav className="actions catalog-pagination" aria-label="Phân trang tủ sách">
          {offset > 0 && <Button variant="outline" onClick={() => changePage(offset - pageSize)}>Trang trước</Button>}
          {offset + pageSize < items.length && <Button variant="outline" onClick={() => changePage(offset + pageSize)}>Trang sau</Button>}
        </nav>}
      </>}
  </section>;
}
