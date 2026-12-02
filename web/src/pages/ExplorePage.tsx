import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { Search } from 'lucide-react';
import { motion, PresenceContext } from 'framer-motion';
import type { BookSummary, BooksResponse, SearchResponse } from '../types/api';
import { apiRequest } from '../services/apiClient';
import { getCatalog, rankCatalogPage } from '../services/catalogClient';
import { recommendAt } from '../services/recommendationClient';
import { getSnapshotId } from '../services/navigation';
import { hasRecommendationConflicts, loadTabState, recommendationExcludes, saveTabState } from '../services/tabStorage';
import type { TabSessionState } from '../services/tabStorage';
import { BookTile } from '../components/BookTile';
import { Button, LoadingState, EmptyState, ErrorState } from '../components/ui';

interface ExplorePageProps {
  onNavigate: (path: string, previewBook?: BookSummary) => void;
}
type ListRequest = { mode: 'catalog'; offset: number } | { mode: 'search'; q: string };

const useIsomorphicLayoutEffect =
  typeof window !== 'undefined' && typeof document !== 'undefined' ? useLayoutEffect : useEffect;

interface CatalogSnapshotCache {
  key: string;
  snapshotId: string | null;
  offset: number;
  total: number;
  books: BookSummary[];
}

let lastCatalogCache: CatalogSnapshotCache | null = null;

function buildCacheKey(snapshotId: string | null, offset: number, state: TabSessionState): string {
  return JSON.stringify({
    snapshotId: snapshotId ?? '',
    offset,
    seeds: state.seed_book_ids,
    excludes: state.exclude_book_ids,
    k: state.recommendation_k ?? 5,
    filters: state.recommendation_filters ?? {},
    conflicts: state.preference_conflicts ?? {},
  });
}

export function ExplorePage({ onNavigate }: ExplorePageProps) {
  const [saved] = useState(loadTabState);
  const initialSnapshot = getSnapshotId();
  const initialCacheKey = buildCacheKey(initialSnapshot, saved.list_state.offset, saved);
  const cachedCatalog =
    lastCatalogCache && lastCatalogCache.key === initialCacheKey ? lastCatalogCache : null;

  const [query, setQuery] = useState(saved.query);
  const [books, setBooks] = useState<BookSummary[]>(() => cachedCatalog?.books ?? []);
  const [loading, setLoading] = useState(() => !cachedCatalog);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [mode, setMode] = useState<ListRequest['mode']>('catalog');
  const [offset, setOffset] = useState(cachedCatalog?.offset ?? saved.list_state.offset);
  const [total, setTotal] = useState(cachedCatalog?.total ?? 0);
  const [leavingBookId, setLeavingBookId] = useState<string | null>(null);
  const hydratedFromCache = useRef(Boolean(cachedCatalog));
  const operation = useRef(0);
  const pending = useRef<string | null>(null);
  const lastRequest = useRef<ListRequest>({ mode: 'catalog', offset: saved.list_state.offset });
  const snapshot = useRef(cachedCatalog?.snapshotId ?? initialSnapshot);
  const rankingCache = useRef<{
    key: string;
    ranked: Promise<BookSummary[]>;
    pages: Map<number, BooksResponse>;
  } | null>(null);
  const initialScroll = useRef(saved.list_state.scroll_y);
  const errorPanel = useRef<HTMLDivElement>(null);

  async function rankCatalog(data: BooksResponse) {
    const { seed_book_ids, recommendation_k, recommendation_filters } = saved;
    if (saved.snapshot_id !== data.snapshot_id || !seed_book_ids.length
      || hasRecommendationConflicts(saved) || data.offset >= data.total) return data.items;

    const key = data.snapshot_id;
    if (rankingCache.current?.key !== key) {
      const ranked = recommendAt({ seed_book_ids, exclude_book_ids: recommendationExcludes(saved), filters: recommendation_filters ?? {},
        k: recommendation_k ?? 5, snapshot_id: data.snapshot_id }, false, AbortSignal.timeout(4000))
        .then(response => response.items);
      rankingCache.current = { key, ranked, pages: new Map() };
    }
    const cache = rankingCache.current;
    cache.pages.set(data.offset, data);
    try {
      return await rankCatalogPage(data, await cache.ranked, async pageOffset => {
        const cached = cache.pages.get(pageOffset);
        if (cached) return cached;
        const page = await getCatalog(pageOffset, data.snapshot_id);
        cache.pages.set(pageOffset, page);
        return page;
      });
    } catch {
      if (rankingCache.current === cache) rankingCache.current = null;
      return data.items;
    }
  }

  async function fetchBooks(request: ListRequest) {
    const key = JSON.stringify(request);
    if (pending.current === key) return;
    pending.current = key;
    const id = ++operation.current;
    lastRequest.current = request;
    setLoading(true);
    setError(null);
    setNotice(null);
    setMode(request.mode);

    try {
      if (request.mode === 'search') {
        const { data } = await apiRequest<SearchResponse>('/search', {
          method: 'POST',
          body: JSON.stringify({ q: request.q, k: 10, filters: {} }),
        });
        if (id !== operation.current) return;
        snapshot.current = data.snapshot_id;
        setBooks(data.items);
        if (data.status === 'weak_match') setNotice('Kết quả có thể chưa sát nhu cầu.');
        return;
      }

      const requestedSnapshot = snapshot.current ?? getSnapshotId();
      const data = await getCatalog(request.offset, requestedSnapshot);
      if (id !== operation.current) return;
      if (requestedSnapshot && data.snapshot_id !== requestedSnapshot) {
        throw new Error('Danh mục trả về dữ liệu khác phiên bản đang xem.');
      }
      snapshot.current = data.snapshot_id;
      const ordered = await rankCatalog(data);
      if (id !== operation.current) return;
      setBooks(ordered);
      setOffset(data.offset);
      setTotal(data.total);
      const nextState = loadTabState();
      saveTabState({
        snapshot_id: data.snapshot_id,
        list_state: { mode: 'catalog', offset: data.offset, limit: data.limit, scroll_y: 0 },
      });
      const cacheKey = buildCacheKey(requestedSnapshot ?? data.snapshot_id, data.offset, {
        ...nextState,
        snapshot_id: data.snapshot_id,
      });
      lastCatalogCache = {
        key: cacheKey,
        snapshotId: data.snapshot_id,
        offset: data.offset,
        total: data.total,
        books: ordered,
      };
    } catch (err) {
      if (id !== operation.current) return;
      const code = typeof err === 'object' && err !== null && 'code' in err ? err.code : null;
      if (request.mode === 'catalog' && code === 'resource_not_found') {
        setError('Phiên bản danh mục đang xem không còn khả dụng.');
      } else {
        setError(err instanceof Error ? err.message : 'Chưa tải được sách. Kiểm tra kết nối và thử lại.');
      }
    } finally {
      if (id === operation.current) {
        pending.current = null;
        setLoading(false);
      }
    }
  }

  useEffect(() => {
    if (!hydratedFromCache.current) {
      void fetchBooks(lastRequest.current);
    }
    return () => { operation.current++; pending.current = null; };
  }, []);

  useIsomorphicLayoutEffect(() => {
    if (!loading && !error && mode === 'catalog' && initialScroll.current) {
      window.scrollTo(0, initialScroll.current);
      initialScroll.current = 0;
      if (hydratedFromCache.current) {
        const current = loadTabState();
        if (current.list_state.scroll_y) {
          saveTabState({ list_state: { ...current.list_state, scroll_y: 0 } });
        }
      }
    }
  }, [loading, error, mode]);

  useEffect(() => {
    if (error) errorPanel.current?.focus();
  }, [error]);

  function catalog(pageOffset = 0) {
    void fetchBooks({ mode: 'catalog', offset: pageOffset });
  }
  function submit(event: FormEvent) {
    event.preventDefault();
    saveTabState({ query });
    if (query.trim()) {
      void fetchBooks({ mode: 'search', q: query.trim() });
    } else {
      catalog(offset);
    }
  }
  function returnToCatalog() {
    setQuery('');
    saveTabState({ query: '' });
    catalog(offset);
  }
  function openBook(path: string, book: BookSummary) {
    setLeavingBookId(book.book_id);
    if (!searching) {
      const state = loadTabState();
      saveTabState({ list_state: { ...state.list_state, scroll_y: window.scrollY, opened_book_id: book.book_id } });
    }
    onNavigate(path, book);
  }

  const searching = mode === 'search';
  const chromeClass = leavingBookId ? 'explore-chrome is-leaving' : 'explore-chrome';

  return (
    <motion.div
      className="app-container page home-page"
      initial={{ opacity: 1 }}
      animate={{ opacity: 1 }}
      exit={{
        opacity: leavingBookId ? 0.999 : 0,
        transition: { duration: 0.22, ease: 'easeOut' },
      }}
    >
      <div className={chromeClass} style={{ transition: 'opacity 0.22s ease' }}>
        <div className="home-toolbar">
          <h1>Khám phá những cuốn sách</h1>
          <form className="home-search" role="search" onSubmit={submit}>
            <label className="sr-only" htmlFor="book-query">Bạn muốn đọc về điều gì?</label>
            <input
              id="book-query"
              className="input-field"
              type="search"
              placeholder="Tìm sách…"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
            <Button type="submit" aria-label="Tìm sách"><Search size={20} aria-hidden="true" /></Button>
          </form>
        </div>
        <div className="section-heading">
          <h2>{searching ? 'Kết quả tìm kiếm' : 'Danh mục sách'}</h2>
          {searching && <Button variant="outline" onClick={returnToCatalog}>Về danh mục</Button>}
        </div>
      </div>

      <section className="catalog-results" aria-label={searching ? 'Kết quả tìm kiếm' : 'Kết quả danh mục'}>
        {notice && <p className={`alert alert-warning ${chromeClass}`} role="status">{notice}</p>}
        {loading ? (
          <LoadingState />
        ) : error ? (
          <div ref={errorPanel} tabIndex={-1}>
            <ErrorState message={error} onRetry={() => void fetchBooks(lastRequest.current)} />
          </div>
        ) : !searching && total > 0 && offset >= total ? (
          <EmptyState
            title="Trang này không còn sách"
            action={<Button variant="outline" onClick={() => catalog()}>Về trang đầu</Button>}
          >
            Danh mục hiện có ít trang hơn. Hãy về trang đầu để tiếp tục xem.
          </EmptyState>
        ) : books.length === 0 ? (
          <EmptyState title={searching ? 'Không tìm thấy sách phù hợp' : 'Danh mục chưa có sách'}>
            {searching ? 'Hãy thử một cụm từ khác.' : 'Hãy quay lại sau khi danh mục được cập nhật.'}
          </EmptyState>
        ) : (
          <>
            <p className={`muted ${chromeClass}`} role="status" style={{ marginBottom: 18, transition: 'opacity 0.22s ease' }}>
              {searching ? `${books.length} kết quả` : `Hiển thị ${offset + 1}–${offset + books.length} trên ${total} sách`}
            </p>
            <PresenceContext.Provider value={null}>
              <div className="book-grid home-book-grid" aria-live="polite">
                {books.map((book) => (
                  <BookTile
                    key={book.book_id}
                    book={book}
                    snapshotId={snapshot.current}
                    isDimmed={leavingBookId !== null && leavingBookId !== book.book_id}
                    onSelectBook={() => setLeavingBookId(book.book_id)}
                    onNavigate={(path) => openBook(path, book)}
                  />
                ))}
              </div>
            </PresenceContext.Provider>
          </>
        )}
        {!searching && !loading && !error && offset < total && (offset > 0 || offset + books.length < total) && (
          <nav className={`actions catalog-pagination ${chromeClass}`} aria-label="Phân trang danh mục" style={{ transition: 'opacity 0.22s ease' }}>
            {offset > 0 && <Button variant="outline" onClick={() => catalog(Math.max(0, offset - 20))}>Trang trước</Button>}
            {offset + books.length < total && <Button variant="outline" onClick={() => catalog(offset + 20)}>Trang sau</Button>}
          </nav>
        )}
      </section>
    </motion.div>
  );
}
