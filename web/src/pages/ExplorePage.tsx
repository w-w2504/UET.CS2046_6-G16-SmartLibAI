import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { ArrowDown, ArrowUpRight, BookOpen, LayoutGrid, List, Search } from 'lucide-react';
import { motion, PresenceContext } from 'framer-motion';
import type { BookSummary, SearchItem, SearchResponse } from '../types/api';
import { ExploreBookCard } from '../components/ExploreBookCard';
import { ExploreSearchControls, type ExploreFilterSection } from '../components/ExploreSearchControls';
import { ErrorState } from '../components/ui';
import { getSnapshotId, withSnapshot } from '../services/navigation';
import { readSavedBookIds, toggleSavedBookId } from '../services/libraryStorage';
import { readReadingPosition } from '../services/readingPosition';
import { genreLabel, topicLabel } from '../services/taxonomy';
import { hasRecommendationConflicts, loadTabState, recommendationExcludes, saveTabState } from '../services/tabStorage';
import { recommendAt } from '../services/recommendationClient';
import { apiRequest } from '../services/apiClient';
import { isBookHidden, visibleBooks } from '../services/bookVisibility';
import { loadExploreCatalog, loadExploreTopics, type ExploreBook, type ExploreCatalog } from '../services/exploreCatalog';
import { EXPLORE_BATCH, explorePath, readExploreReturn, readExploreState, rememberExplore, type ExploreState, type ExploreFilterKey } from '../services/exploreNavigation';
import '../styles/explore.css';

const useClientLayoutEffect = typeof document !== 'undefined' ? useLayoutEffect : useEffect;
const SEARCH_TIMEOUT_MS = 12_000;

export function ExplorePage({ onNavigate, search, preferencesRevision }: {
  onNavigate: (path: string, previewBook?: BookSummary) => void; search?: string; preferencesRevision?: number;
}) {
  const [state, setState] = useState(() => readExploreState(search ?? window.location.search));
  const [debouncedQuery, setDebouncedQuery] = useState(state.q);
  const [catalog, setCatalog] = useState<ExploreCatalog | null>(null);
  const [books, setBooks] = useState<ExploreBook[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  const [topicError, setTopicError] = useState('');
  const [topicRetry, setTopicRetry] = useState(0);
  const [loadingTopics, setLoadingTopics] = useState(false);
  const [topicsReady, setTopicsReady] = useState(false);
  const [savedIds, setSavedIds] = useState(readSavedBookIds);
  const [rankedIds, setRankedIds] = useState<string[]>([]);
  const [searchItems, setSearchItems] = useState<SearchItem[] | null>(null);
  const [searchLoading, setSearchLoading] = useState(false);
  const [searchError, setSearchError] = useState('');
  const [weakMatch, setWeakMatch] = useState(false);
  const [searchRetry, setSearchRetry] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const [searchHost, setSearchHost] = useState<HTMLElement | null>(null);
  const stateRef = useRef(state);
  const restoring = useRef(true);
  const snapshot = new URLSearchParams(search ?? window.location.search).get('snapshot_id');
  const initialSnapshot = useRef(getSnapshotId());
  const snapshotRef = useRef<string | null>(snapshot ?? initialSnapshot.current);

  useClientLayoutEffect(() => {
    const host = document.getElementById('explore-header-search');
    if (host !== searchHost) setSearchHost(host);
  });

  // URL drives Back/Forward; typing replaces history to avoid an entry per character.
  useEffect(() => {
    const restore = () => {
      if (window.location.pathname !== '/') return;
      restoring.current = true;
      const next = readExploreState(window.location.search);
      stateRef.current = next; setState(next); setDebouncedQuery(next.q);
    };
    restore();
    window.addEventListener('popstate', restore);
    return () => window.removeEventListener('popstate', restore);
  }, [search]);

  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedQuery(state.q), 200);
    return () => window.clearTimeout(timer);
  }, [state.q]);

  useEffect(() => {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 30000);
    let active = true;
    setLoading(true); setError(''); setTopicsReady(false); setTopicError(''); setRankedIds([]);
    loadExploreCatalog(snapshot ?? initialSnapshot.current, controller.signal).then(data => {
      if (!active) return;
      snapshotRef.current = data.snapshotId;
      setCatalog(data); setBooks(data.books);
      saveTabState({ snapshot_id: data.snapshotId });
      window.history.replaceState(window.history.state, '', withSnapshot(explorePath(stateRef.current, window.location.search), data.snapshotId));
    }).catch(err => {
      if (active) setError(controller.signal.aborted ? 'Tải thư viện mất quá lâu. Vui lòng thử lại.'
        : err instanceof Error ? err.message : 'Chưa tải được thư viện. Vui lòng thử lại.');
      controller.abort();
    }).finally(() => {
      window.clearTimeout(timeout);
      if (active) setLoading(false);
    });
    return () => { active = false; window.clearTimeout(timeout); controller.abort(); };
  }, [snapshot, retry]);

  // Keep preference-based recommendations without delaying browsing or changing preferences.
  useEffect(() => {
    if (!catalog) return;
    setRankedIds([]);
    const preferences = loadTabState();
    if (preferences.snapshot_id !== catalog.snapshotId || !preferences.seed_book_ids.length || hasRecommendationConflicts(preferences)) return;
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 4000);
    recommendAt({ seed_book_ids: preferences.seed_book_ids, exclude_book_ids: recommendationExcludes(preferences),
      filters: preferences.recommendation_filters ?? {}, k: preferences.recommendation_k ?? 5,
      snapshot_id: catalog.snapshotId }, false, controller.signal)
      .then(data => { if (!controller.signal.aborted) setRankedIds(data.items.map(book => book.book_id)); })
      .catch(() => { /* Catalog suggestions remain available. */ })
      .finally(() => window.clearTimeout(timeout));
    return () => { controller.abort(); window.clearTimeout(timeout); };
  }, [catalog, preferencesRevision]);

  useEffect(() => {
    if (!catalog) return;
    const q = debouncedQuery.normalize('NFC').trim();
    setSearchItems(null); setSearchError(''); setWeakMatch(false);
    if (!q) { setSearchLoading(false); return; }
    if (q.length > 500) { setSearchError('Nội dung tìm kiếm không được vượt quá 500 ký tự.'); return; }
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), SEARCH_TIMEOUT_MS);
    let active = true;
    setSearchLoading(true);
    const filters = {
      ...(state.authors.length ? { authors: state.authors } : {}),
      ...(state.genres.length ? { genres: state.genres } : {}),
      ...(state.fulltext ? { has_fulltext: true } : {}),
    };
    apiRequest<SearchResponse>('/search', { method: 'POST', signal: controller.signal,
      body: JSON.stringify({ q, k: 20, filters, snapshot_id: catalog.snapshotId }) })
      .then(({ data }) => {
        if (!active) return;
        if (data.snapshot_id !== catalog.snapshotId || !Array.isArray(data.items)
          || data.items.some((item, index) => item.rank !== index + 1)
          || new Set(data.items.map(item => item.book_id)).size !== data.items.length
          || data.items.some(item => !isBookHidden(item) && !catalog.books.some(book => book.book_id === item.book_id))) {
          throw new Error('Kết quả tìm kiếm không khớp bộ dữ liệu đang xem.');
        }
        setSearchItems(visibleBooks(data.items));
        setWeakMatch(data.status === 'weak_match');
      })
      .catch(reason => {
        if (!active) return;
        setSearchError(controller.signal.aborted ? 'Tìm kiếm mất quá nhiều thời gian. Bạn có thể thử lại.'
          : reason && typeof reason.message === 'string' ? reason.message : 'Không thể tìm kiếm. Vui lòng thử lại.');
      })
      .finally(() => {
        window.clearTimeout(timeout);
        if (active) setSearchLoading(false);
      });
    return () => { active = false; window.clearTimeout(timeout); controller.abort(); };
  }, [catalog, debouncedQuery, state.authors, state.genres, state.fulltext, searchRetry]);

  const genreNames = useMemo(() => new Map(catalog?.facets?.genres.map(item => [item.code, item.label]) ?? []), [catalog]);
  const topicNames = useMemo(() => new Map(catalog?.facets?.topics.map(item => [item.code, item.label]) ?? []), [catalog]);
  const filterSections = useMemo<ExploreFilterSection[]>(() => {
    const authorCounts = new Map<string, number>();
    books.forEach(book => book.authors.forEach(author => authorCounts.set(author, (authorCounts.get(author) ?? 0) + 1)));
    const authors = [...new Set([...authorCounts.keys(), ...state.authors])]
      .sort((a, b) => (authorCounts.get(b) ?? 0) - (authorCounts.get(a) ?? 0) || a.localeCompare(b, 'vi'));
    return [
      { key: 'authors', label: 'Tác giả', options: authors.map(value => ({ value, label: value })) },
      { key: 'genres', label: 'Thể loại', options: [...new Set([...books.flatMap(book => book.genres), ...state.genres])]
        .map(value => ({ value, label: genreNames.get(value) ?? genreLabel(value) })) },
      { key: 'topics', label: 'Danh mục', options: [...new Set([...topicNames.keys(), ...books.flatMap(book => book.topics ?? []), ...state.topics])]
        .map(value => ({ value, label: topicNames.get(value) ?? topicLabel(value) })) },
    ];
  }, [books, genreNames, topicNames, state.authors, state.genres, state.topics]);
  const needsTopics = state.topics.length > 0;

  useEffect(() => {
    if (!catalog || !needsTopics || topicsReady) return;
    let active = true;
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 60000);
    setLoadingTopics(true); setTopicError('');
    loadExploreTopics(catalog, controller.signal).then(result => {
      if (active) { setBooks(result); setTopicsReady(true); }
    }).catch(() => {
      if (active) setTopicError('Chưa tải được chủ đề sách. Vui lòng thử lại.');
      controller.abort();
    }).finally(() => {
      window.clearTimeout(timeout);
      if (active) setLoadingTopics(false);
    });
    return () => { active = false; controller.abort(); window.clearTimeout(timeout); setLoadingTopics(false); };
  }, [catalog, needsTopics, topicsReady, topicRetry]);

  const results = useMemo(() => {
    if (debouncedQuery.trim()) {
      if (!searchItems) return [];
      const details = new Map(books.map(book => [book.book_id, book]));
      return searchItems.map(item => ({ ...item, topics: details.get(item.book_id)?.topics }))
        .filter(book => !state.topics.length || state.topics.some(topic => book.topics?.includes(topic)));
    }
    const filtered = books.filter(book =>
      (!state.authors.length || state.authors.some(author => book.authors.includes(author)))
      && (!state.genres.length || state.genres.some(genre => book.genres.includes(genre)))
      && (!state.topics.length || state.topics.some(topic => book.topics?.includes(topic)))
      && (!state.fulltext || book.has_fulltext));
    if (rankedIds.length) {
      const ranks = new Map(rankedIds.map((id, rank) => [id, rank]));
      filtered.sort((a, b) => (ranks.get(a.book_id) ?? rankedIds.length) - (ranks.get(b.book_id) ?? rankedIds.length));
    }
    return filtered;
  }, [books, debouncedQuery, searchItems, state.fulltext, state.authors, state.genres, state.topics, rankedIds]);
  const visible = useMemo(() => results.slice(0, state.page * EXPLORE_BATCH), [results, state.page]);
  const positions = useMemo(() => new Map(books.flatMap(book => {
    const position = readReadingPosition(book.book_id, catalog?.snapshotId);
    return position ? [[book.book_id, position] as const] : [];
  })), [books, catalog]);
  const pendingTopics = needsTopics && !topicsReady;
  const busy = loading || searchLoading || state.q !== debouncedQuery || loadingTopics || (pendingTopics && !topicError);

  function remember() {
    if (window.location.pathname !== '/') return;
    rememberExplore(window.location.pathname + window.location.search, window.scrollY, snapshotRef.current);
    window.history.replaceState({ ...window.history.state, exploreScroll: window.scrollY }, '');
  }
  function change(patch: Partial<ExploreState>, replace = false) {
    remember(); restoring.current = false;
    const next = { ...stateRef.current, ...patch };
    stateRef.current = next; setState(next);
    window.history[replace ? 'replaceState' : 'pushState']({ exploreScroll: window.scrollY }, '', explorePath(next, window.location.search));
    remember();
  }
  function reset() {
    change({ q: '', fulltext: false, authors: [], genres: [], topics: [], page: 1 });
    setDebouncedQuery('');
  }
  function toggleFilter(key: ExploreFilterKey, value: string, fromSuggestion = false) {
    const current = stateRef.current[key];
    change({ [key]: current.includes(value) ? current.filter(item => item !== value) : [...current, value],
      ...(fromSuggestion ? { q: '' } : {}), page: 1 }, fromSuggestion);
    if (fromSuggestion) setDebouncedQuery('');
  }
  function open(path: string, book: ExploreBook) { remember(); onNavigate(path, book); }

  useClientLayoutEffect(() => {
    if (busy || error || !restoring.current) return;
    const saved = readExploreReturn();
    const exact = saved?.path === window.location.pathname + window.location.search;
    const scroll = window.history.state?.exploreScroll ?? (exact ? saved.scroll : 0);
    const frame = window.requestAnimationFrame(() => { window.scrollTo(0, scroll); restoring.current = false; });
    return () => window.cancelAnimationFrame(frame);
  }, [busy, error, visible, state]);

  useEffect(() => {
    const shortcut = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement;
      if (event.key === '/' && !event.ctrlKey && !event.metaKey && !event.altKey && !event.isComposing
        && !target.closest('input, textarea, select, [contenteditable="true"]')) {
        event.preventDefault(); input.current?.focus();
      }
    };
    const syncSaved = () => setSavedIds(readSavedBookIds());
    window.addEventListener('keydown', shortcut); window.addEventListener('focus', syncSaved); window.addEventListener('storage', syncSaved);
    return () => { window.removeEventListener('keydown', shortcut); window.removeEventListener('focus', syncSaved); window.removeEventListener('storage', syncSaved); };
  }, []);
  useEffect(() => {
    let timer = 0;
    const scroll = () => {
      if (restoring.current || loading) return;
      window.clearTimeout(timer); timer = window.setTimeout(remember, 120);
    };
    window.addEventListener('scroll', scroll, { passive: true });
    return () => { window.clearTimeout(timer); window.removeEventListener('scroll', scroll); };
  }, [loading]);

  return <motion.div className="explore-page app-container" initial={false} animate={{ opacity: 1 }} exit={{ opacity: 0, transition: { duration: 0.15 } }}>
    <header className="explore-intro">
      <h1>Khám phá thư viện</h1>
      {searchHost && createPortal(<ExploreSearchControls state={state} sections={filterSections} inputRef={input} loading={loading}
        onQuery={(q, immediate) => { change({ q, page: 1 }, true); if (immediate) setDebouncedQuery(q); }}
        onToggle={(key, value) => toggleFilter(key, value)}
        onSuggest={(key, value) => toggleFilter(key, value, true)}
        onFulltext={() => change({ fulltext: !stateRef.current.fulltext, page: 1 })} />, searchHost)}
    </header>
    <section className="explore-results" aria-label="Danh mục sách" aria-busy={busy}>
      {!!debouncedQuery.trim() && weakMatch && !searchError && <p className="alert alert-warning" role="status">Kết quả có thể chưa sát nhu cầu.</p>}
      {!!debouncedQuery.trim() && state.topics.length > 0 && <p className="alert alert-warning" role="status">Bộ lọc Danh mục được áp dụng trong tối đa 20 kết quả tìm kiếm ngữ nghĩa đầu tiên.</p>}
      <div className="explore-results-toolbar">
        <div className="explore-results-count">
          <button type="button" className="explore-fulltext" aria-pressed={state.fulltext}
            onClick={() => change({ fulltext: !state.fulltext, page: 1 })}>
            <BookOpen size={16} aria-hidden="true" /> Toàn văn
          </button>
        </div>
        <div className="explore-display-controls">
          <div className="explore-view-toggle" role="group" aria-label="Kiểu hiển thị">
            <button type="button" aria-label="Lưới bìa" aria-pressed={state.view === 'grid'} onClick={() => change({ view: 'grid' })}><LayoutGrid size={18} aria-hidden="true" /></button>
            <button type="button" aria-label="Danh sách" aria-pressed={state.view === 'list'} onClick={() => change({ view: 'list' })}><List size={20} aria-hidden="true" /></button>
          </div>
        </div>
      </div>
      {error ? <ErrorState message={error} onRetry={() => setRetry(value => value + 1)} />
        : searchError ? <ErrorState message={searchError} onRetry={() => setSearchRetry(value => value + 1)} />
        : pendingTopics && topicError ? <ErrorState message={topicError} onRetry={() => setTopicRetry(value => value + 1)} />
        : busy ? <div className={`explore-grid explore-skeletons${state.view === 'list' ? ' is-list' : ''}`} aria-label="Đang tải danh mục">
          {Array.from({ length: 12 }, (_, i) => <div className="explore-skeleton" key={i} aria-hidden="true"><div /><span /><span /></div>)}
        </div> : !visible.length ? <div className="explore-empty"><Search size={28} strokeWidth={1} aria-hidden="true" /><h2>Chưa tìm thấy cuốn sách phù hợp</h2>
          <p>Thử từ khóa khác hoặc bỏ bớt các mục đang chọn trong bộ lọc.</p><button type="button" onClick={reset}>Xem toàn bộ sách <ArrowUpRight size={16} aria-hidden="true" /></button></div>
        : <><PresenceContext.Provider value={null}><div className={`explore-grid${state.view === 'list' ? ' is-list' : ''}`}>
          {visible.map(book => <ExploreBookCard key={book.book_id} book={book} snapshotId={catalog!.snapshotId} saved={savedIds.includes(book.book_id)} progress={positions.get(book.book_id)} genreNames={genreNames}
            onOpen={open} onSave={() => { toggleSavedBookId(book.book_id); setSavedIds(readSavedBookIds()); }} />)}
        </div></PresenceContext.Provider>
          {visible.length < results.length && <div className="explore-load-more"><button type="button" onClick={() => change({ page: state.page + 1 })}>Xem thêm <ArrowDown size={16} aria-hidden="true" /></button></div>}</>}
    </section>
  </motion.div>;
}
