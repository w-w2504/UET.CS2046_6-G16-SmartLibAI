import React, { useState, useEffect, useCallback, useRef } from 'react';
import { AnimatePresence, LayoutGroup, MotionConfig, motion } from 'framer-motion';
import type { BookSummary } from './types/api';
import { Header } from './components/Header';
import { ExplorePage } from './pages/ExplorePage';
import { SearchPage } from './pages/SearchPage';
import { DetailPage } from './pages/DetailPage';
import { BookshelfPage } from './pages/BookshelfPage';
import { ReaderPage } from './pages/ReaderPage';
import { getStorageNotice, loadTabState } from './services/tabStorage';
import { withSnapshot, getSnapshotId } from './services/navigation';
import { checkHealth } from './services/apiClient';
import { migratePreferences, removeFavorite } from './services/preferenceSelection';
import { isDemo } from './services/demo';
import { DemoPanel } from './components/DemoPanel';
import { BookOpeningTransition, type ReadingTransition } from './components/BookOpeningTransition';
import { isHiddenBookRoute } from './services/bookVisibility';

export const App: React.FC = () => {
  const [currentPath, setCurrentPath] = useState(window.location.pathname);
  const [currentSearch, setCurrentSearch] = useState(window.location.search);
  const [snapshotId, setSnapshotId] = useState(getSnapshotId);
  const [storageNotice, setStorageNotice] = useState<string | null>(null);
  const [activeSnapshot, setActiveSnapshot] = useState<string | null>(null);
  const [switchingSnapshot, setSwitchingSnapshot] = useState(false);
  const [snapshotError, setSnapshotError] = useState<string | null>(null);
  const [preferencesRevision, setPreferencesRevision] = useState(0);
  const snapshotRequest = useRef<AbortController | null>(null);
  const [previewBook, setPreviewBook] = useState<BookSummary | null>(null);
  const [readingBook, setReadingBook] = useState<BookSummary | null>(null);
  const [readingTransition, setReadingTransition] = useState<ReadingTransition | null>(null);
  const isReading = currentPath.startsWith('/read/');
  const readerReady = useCallback(() => {
    setReadingTransition(current => current?.phase === 'waiting' ? { ...current, phase: 'ready' } : current);
  }, []);

  useEffect(() => {
    document.getElementById('main-content')?.focus({ preventScroll: true });
  }, [currentPath]);

  const updateSeeds = () => {
    setSnapshotId(getSnapshotId());
    setStorageNotice(getStorageNotice());
  };

  useEffect(() => {
    updateSeeds();
    // Kiểm tra health check và ghi nhận snapshot_id ban đầu
    let active = true;
    checkHealth()
      .then((data) => {
        if (active) {
          setActiveSnapshot(data.snapshot_id);
          updateSeeds();
        }
      })
      .catch((err) => console.warn('Health check warning:', err));

    const handlePopState = () => {
      setCurrentPath(window.location.pathname);
      setCurrentSearch(window.location.search);
      setSnapshotId(getSnapshotId());
      setPreviewBook(null);
      setReadingTransition(null);
    };
    window.addEventListener('popstate', handlePopState);
    return () => {
      active = false;
      snapshotRequest.current?.abort();
      window.removeEventListener('popstate', handlePopState);
    };
  }, []);

  async function loadNewSnapshot() {
    if (!activeSnapshot || snapshotRequest.current) return;
    const controller = new AbortController();
    snapshotRequest.current = controller;
    setSwitchingSnapshot(true);
    setSnapshotError(null);
    const timer = window.setTimeout(() => controller.abort(), 12_000);
    try {
      const health = await checkHealth(controller.signal);
      if (!health.snapshot_id) throw new Error('Bộ dữ liệu mới chưa sẵn sàng.');
      setActiveSnapshot(health.snapshot_id);
      // Migration already verifies the target catalog. A health probe can time out independently.
      await migratePreferences(health.snapshot_id, controller.signal);
      const target = new URL(window.location.href);
      target.searchParams.set('snapshot_id', health.snapshot_id);
      target.searchParams.delete('chunk_id');
      target.searchParams.delete('resume');
      setReadingBook(null);
      setReadingTransition(null);
      setStorageNotice(getStorageNotice());
      navigate(target.pathname + target.search + target.hash);
      setPreferencesRevision(revision => revision + 1);
    } catch (error) {
      const message = error && typeof error === 'object' && 'message' in error && typeof error.message === 'string'
        ? error.message : 'Chưa tải được bộ dữ liệu mới.';
      setSnapshotError(controller.signal.aborted ? 'Quá thời gian tải bộ dữ liệu mới. Bạn có thể thử lại.' : message);
    } finally {
      window.clearTimeout(timer);
      snapshotRequest.current = null;
      setSwitchingSnapshot(false);
    }
  }

  const tabState = loadTabState();
  const preferenceConflicts = tabState.snapshot_id === snapshotId ? Object.entries(tabState.preference_conflicts ?? {}) : [];

  const navigate = useCallback((path: string, bookPreview?: BookSummary) => {
    const target = withSnapshot(path);
    const parsed = new URL(target, 'http://smartlib.local');
    setPreviewBook(bookPreview && parsed.pathname.startsWith('/books/') ? bookPreview : null);
    window.history.pushState({}, '', target);
    setCurrentPath(window.location.pathname);
    setCurrentSearch(window.location.search);
    setSnapshotId(getSnapshotId());
    if (parsed.pathname !== '/' && !parsed.pathname.startsWith('/books/')) {
      window.scrollTo(0, 0);
    }
  }, []);

  const renderPage = () => {
    if (isHiddenBookRoute(currentPath)) {
      return <section className="app-container" style={{ padding: '48px 0' }}>
        <h1>Sách không khả dụng trên bản demo này.</h1>
        <button className="btn btn-primary" onClick={() => navigate('/')}>Về Khám phá</button>
      </section>;
    }
    if (currentPath === '/' || currentPath === '') {
      return (
        <ExplorePage key="explore" search={currentSearch} onNavigate={navigate} preferencesRevision={preferencesRevision} />
      );
    }
    if (currentPath === '/search') {
      return (
        <motion.div
          key={`search:${snapshotId ?? 'active'}`}
          initial={{ opacity: 0 }}
          animate={{ opacity: 1, transition: { duration: 0.2 } }}
          exit={{ opacity: 0, transition: { duration: 0.15 } }}
        >
          <SearchPage onNavigate={navigate} />
        </motion.div>
      );
    }
    if (currentPath === '/library') {
      return <BookshelfPage key={`library:${snapshotId ?? 'active'}:${preferencesRevision}`}
        search={currentSearch} onNavigate={navigate} />;
    }
    if (currentPath.startsWith('/books/')) {
      const bookId = decodeURIComponent(currentPath.replace('/books/', ''));
      return (
        <DetailPage
          key={`book:${bookId}:${currentSearch}`}
          bookId={bookId}
          initialBook={previewBook?.book_id === bookId ? previewBook : null}
          onNavigate={navigate}
          onSeedChange={updateSeeds}
          opening={readingTransition?.book.book_id === bookId}
          onRead={(book, origin, targetSnapshot) => {
            if (readingTransition) return;
            setReadingBook(book);
            setReadingTransition({ book, origin: { left: origin.left, top: origin.top, width: origin.width, height: origin.height },
              snapshotId: targetSnapshot, phase: 'opening' });
          }}
        />
      );
    }
    const readerRoute = currentPath.match(/^\/read\/([^/]+)(?:\/([^/]+))?\/?$/);
    if (readerRoute) {
      const [, bookId, chapterId] = readerRoute;
      const params = new URLSearchParams(currentSearch);
      return (
        <motion.div
          key={`reader:${bookId}`}
          initial={{ opacity: 0 }}
          animate={{ opacity: 1, transition: { duration: 0.2 } }}
          exit={{ opacity: 0, transition: { duration: 0.15 } }}
        >
          <ReaderPage
            bookId={bookId}
            chapterId={chapterId}
            chunkId={params.get('chunk_id') || undefined}
            onNavigate={navigate}
            snapshotId={params.get('snapshot_id') || undefined}
            fixture={import.meta.env.DEV && params.get('reader_fixture') === '1'}
            book={readingBook?.book_id === decodeURIComponent(bookId) ? readingBook : null}
            onReady={readerReady}
          />
        </motion.div>
      );
    }

    return (
      <motion.div
        key="not-found"
        className="app-container"
        style={{ padding: '48px 0', textAlign: 'center' }}
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
      >
        <h2>404 - Không tìm thấy trang</h2>
        <button
          type="button"
          className="btn btn-primary"
          style={{ marginTop: 16 }}
          onClick={() => navigate('/')}
        >
          Về trang chủ
        </button>
      </motion.div>
    );
  };

  return (
    <MotionConfig reducedMotion="user">
      <div style={{ minHeight: '100vh', display: 'flex', flexDirection: 'column' }}>
        <a className="skip-link" href="#main-content">Đến nội dung chính</a>
        {!isReading && <Header onNavigate={navigate} bookshelf={currentPath === '/library'} explore={currentPath === '/'} />}
        {isDemo && <DemoPanel />}
        {storageNotice && (
          <p className="app-container alert alert-warning" role="status">
            {storageNotice}
          </p>
        )}
        {!isDemo && activeSnapshot && snapshotId && activeSnapshot !== snapshotId && (
          <section className="app-container alert alert-warning" aria-label="Cập nhật bộ dữ liệu">
            <span role="status">{switchingSnapshot ? 'Đang kiểm tra bộ dữ liệu mới…' : 'Có bộ dữ liệu mới.'}</span>{' '}
            <button className="btn btn-outline" type="button" disabled={switchingSnapshot}
              onClick={() => void loadNewSnapshot()}>Tải dữ liệu mới</button>
            {snapshotError && <p role="alert">{snapshotError}</p>}
          </section>
        )}
        {!isDemo && preferenceConflicts.length > 0 && (
          <section className="app-container alert alert-warning" aria-label="Lựa chọn cần kiểm tra">
            <p>Một số lựa chọn cần kiểm tra sau khi đổi bộ dữ liệu.</p>
            <ul>{preferenceConflicts.map(([id, reason]) => <li key={id}>
              {tabState.preference_books?.[id]?.title ?? id}. {reason}{' '}
              <button className="btn btn-outline" type="button" onClick={() => {
                removeFavorite(id, true);
                setStorageNotice(getStorageNotice());
                setPreferencesRevision(revision => revision + 1);
              }}>Bỏ lựa chọn</button>
            </li>)}</ul>
          </section>
        )}
        <main id="main-content" className={currentPath === '/library' ? 'bookshelf-main' : undefined}
          data-snapshot-id={snapshotId || undefined} tabIndex={-1} style={{ flex: 1 }}>
          <LayoutGroup>
            <AnimatePresence mode="wait" initial={false}>
              {renderPage()}
            </AnimatePresence>
          </LayoutGroup>
        </main>
        {readingTransition && <BookOpeningTransition transition={readingTransition}
          onOpened={() => {
            setReadingTransition(current => current ? { ...current, phase: 'waiting' } : null);
            navigate(withSnapshot(`/read/${encodeURIComponent(readingTransition.book.book_id)}`, readingTransition.snapshotId));
          }}
          onFinished={() => setReadingTransition(null)} />}
        {!isReading && <footer
          style={{
            borderTop: '1px solid var(--border-color)',
            background: 'var(--bg-app)',
            padding: '24px 0',
            textAlign: 'center',
            color: 'var(--text-muted)',
            fontSize: '0.875rem',
          }}
        >
          <div className="app-container">
            SmartLibAI · BTL môn Trí tuệ nhân tạo (CS2046)
          </div>
        </footer>}
      </div>
    </MotionConfig>
  );
};
