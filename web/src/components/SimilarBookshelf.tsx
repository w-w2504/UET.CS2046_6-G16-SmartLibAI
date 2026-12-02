import { useEffect, useRef, useState, type MouseEvent } from 'react';
import { Bookmark, BookmarkCheck, BookOpen } from 'lucide-react';
import { PresenceContext } from 'framer-motion';
import type { BookSummary, RecommendationItem } from '../types/api';
import { recommendAt } from '../services/recommendationClient';
import { readSavedBookIds, toggleSavedBookId } from '../services/libraryStorage';
import { genreLabel } from '../services/taxonomy';
import { withSnapshot } from '../services/navigation';
import { BookCover } from './BookCover';
import '../styles/similar-books.css';

const cache = new Map<string, RecommendationItem[]>();

export function SimilarBookshelf({ book, snapshotId, onNavigate, opening = false }: {
  book: BookSummary;
  snapshotId: string;
  onNavigate: (path: string) => void;
  opening?: boolean;
}) {
  const [onlyFulltext, setOnlyFulltext] = useState(false);
  const [items, setItems] = useState<RecommendationItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [retry, setRetry] = useState(0);
  const [savedIds, setSavedIds] = useState(readSavedBookIds);
  const operation = useRef(0);

  useEffect(() => {
    const id = ++operation.current;
    const key = `${snapshotId}:${book.book_id}:${onlyFulltext}`;
    const cached = cache.get(key);
    setFailed(false);
    if (cached) { setItems(cached); setLoading(false); return; }

    const controller = new AbortController();
    let active = true;
    setLoading(true);
    setItems([]);
    const timer = window.setTimeout(() => {
      controller.abort();
      if (active && operation.current === id) { setLoading(false); setFailed(true); }
    }, 12000);

    // Similar mode uses the existing GET endpoint and never writes reading preferences.
    recommendAt({ seed_book_ids: [book.book_id], exclude_book_ids: [], k: 6,
      filters: onlyFulltext ? { has_fulltext: true } : {}, snapshot_id: snapshotId }, true, controller.signal)
      .then(response => {
        if (!active || controller.signal.aborted || operation.current !== id) return;
        const works = new Set<string>();
        const next = response.items.filter(item => {
          if (item.book_id === book.book_id || item.work_id === book.work_id || works.has(item.work_id)) return false;
          works.add(item.work_id); return true;
        });
        if (cache.size >= 24) cache.delete(cache.keys().next().value!);
        cache.set(key, next);
        setItems(next);
      })
      .catch(() => { if (active && operation.current === id) setFailed(true); })
      .finally(() => {
        window.clearTimeout(timer);
        if (active && operation.current === id) setLoading(false);
      });
    return () => { active = false; controller.abort(); window.clearTimeout(timer); };
  }, [book.book_id, book.work_id, snapshotId, onlyFulltext, retry]);

  useEffect(() => {
    const sync = () => setSavedIds(readSavedBookIds());
    window.addEventListener('storage', sync); window.addEventListener('focus', sync);
    return () => { window.removeEventListener('storage', sync); window.removeEventListener('focus', sync); };
  }, []);

  function open(event: MouseEvent<HTMLAnchorElement>, path: string) {
    if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault(); onNavigate(path);
  }

  return <section id="similar-books" className={`similar-shelf${opening ? ' is-opening' : ''}`}
    aria-labelledby="similar-books-title" aria-busy={loading}>
    <div className="similar-shelf-heading">
      <div><h2 id="similar-books-title" tabIndex={-1}>Sách tương tự</h2><p>Dựa trên “{book.title}”</p></div>
      <button type="button" className="similar-fulltext" aria-pressed={onlyFulltext}
        onClick={() => setOnlyFulltext(value => !value)}><BookOpen size={16} aria-hidden="true" /> Toàn văn</button>
    </div>

    {loading ? <>
      <p className="sr-only" role="status">Đang tìm sách tương tự…</p>
      <div className="similar-shelf-grid" aria-hidden="true">{Array.from({ length: 6 }, (_, index) =>
        <div className="similar-skeleton" key={index}><div /><span /><span /></div>)}</div>
    </> : failed ? <div className="similar-message" role="alert">
      <p>Chưa tải được sách tương tự. Bạn có thể thử lại.</p>
      <button type="button" onClick={() => setRetry(value => value + 1)}>Thử lại</button>
    </div> : !items.length ? <div className="similar-message" role="status">
      <p>{onlyFulltext ? 'Chưa có sách tương tự có toàn văn. Bấm lại “Toàn văn” để xem thêm lựa chọn.' : 'Chưa có sách tương tự phù hợp với cuốn sách này.'}</p>
    </div> : <PresenceContext.Provider value={null}>
      <div className="similar-shelf-grid">{items.map(item => {
        const path = withSnapshot(`/books/${encodeURIComponent(item.book_id)}`, snapshotId);
        const saved = savedIds.includes(item.book_id);
        return <article key={item.book_id} className="similar-book">
          <div className="similar-cover-stage">
            <a className="similar-cover-link" href={path} aria-label={`Xem sách: ${item.title}`} onClick={event => open(event, path)}>
              <BookCover bookId={item.book_id} coverUrl={item.cover_url} title={item.title} decorative />
            </a>
            <button type="button" className={`similar-save${saved ? ' is-saved' : ''}`} aria-pressed={saved}
              aria-label={`${saved ? 'Bỏ lưu' : 'Lưu sách'}: ${item.title}`} onClick={() => {
                toggleSavedBookId(item.book_id); setSavedIds(readSavedBookIds());
              }}>{saved ? <BookmarkCheck size={17} aria-hidden="true" /> : <Bookmark size={17} aria-hidden="true" />}</button>
          </div>
          <h3><a href={path} onClick={event => open(event, path)}>{item.title}</a></h3>
          <p className="similar-author" title={item.authors.join(', ')}>{item.authors.join(', ') || 'Chưa có tác giả'}</p>
          <p className="similar-genres">{item.genres.map(genreLabel).slice(0, 2).join(' · ')}</p>
          {item.has_fulltext && <span className="similar-readable"><BookOpen size={12} aria-hidden="true" /> Có toàn văn</span>}
        </article>;
      })}</div>
    </PresenceContext.Provider>}
  </section>;
}
