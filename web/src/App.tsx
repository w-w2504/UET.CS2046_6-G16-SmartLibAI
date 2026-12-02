import React, { useState, useEffect, useCallback } from 'react';
import { AnimatePresence, LayoutGroup, MotionConfig, motion } from 'framer-motion';
import type { BookSummary } from './types/api';
import { Header } from './components/Header';
import { ExplorePage } from './pages/ExplorePage';
import { SearchPage } from './pages/SearchPage';
import { DetailPage } from './pages/DetailPage';
import { BookshelfPage } from './pages/BookshelfPage';
import { RecommendPage } from './pages/RecommendPage';
import { ReaderPage } from './pages/ReaderPage';
import { getStorageNotice } from './services/tabStorage';
import { withSnapshot, getSnapshotId } from './services/navigation';
import { checkHealth } from './services/apiClient';
import { isDemo } from './services/demo';
import { DemoPanel } from './components/DemoPanel';
import { BookOpeningTransition, type ReadingTransition } from './components/BookOpeningTransition';

export const App: React.FC = () => {
  const [currentPath, setCurrentPath] = useState(window.location.pathname);
  const [currentSearch, setCurrentSearch] = useState(window.location.search);
  const [snapshotId, setSnapshotId] = useState(getSnapshotId);
  const [storageNotice, setStorageNotice] = useState<string | null>(null);
  const [activeSnapshot, setActiveSnapshot] = useState<string | null>(null);
  const [previewBook, setPreviewBook] = useState<BookSummary | null>(null);
  const [readingBook, setReadingBook] = useState<BookSummary | null>(null);
  const [readingTransition, setReadingTransition] = useState<ReadingTransition | null>(null);
  const isReading = currentPath.startsWith('/read/');
  const readerReady = useCallback(() => {
    setReadingTransition(current => current?.phase === 'waiting' ? { ...current, phase: 'ready' } : current);
  }, []);

  useEffect(() => {
    if (!readingTransition) document.getElementById('main-content')?.focus({ preventScroll: true });
  }, [currentPath, !!readingTransition]);

  useEffect(() => {
    if (!readingTransition) return;
    // The overlay covers both routes; keyboard navigation must not reach either
    // route until the incoming page is ready, including when data loading fails.
    const surfaces = Array.from(document.querySelectorAll<HTMLElement>('#main-content, .app-header, .app-footer'));
    surfaces.forEach(element => { element.inert = true; });
    return () => { surfaces.forEach(element => { element.inert = false; }); };
  }, [!!readingTransition]);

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
      window.removeEventListener('popstate', handlePopState);
    };
  }, []);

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
    if (currentPath === '/' || currentPath === '') {
      return (
        <ExplorePage key={`explore:${currentSearch}`} onNavigate={navigate} />
      );
    }
    if (currentPath === '/search') {
      return (
        <motion.div
          key="search"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1, transition: { duration: 0.2 } }}
          exit={{ opacity: 0, transition: { duration: 0.15 } }}
        >
          <SearchPage onNavigate={navigate} />
        </motion.div>
      );
    }
    if (currentPath === '/library') {
      return <BookshelfPage key="library" search={currentSearch} onNavigate={navigate} />;
    }
    if (currentPath === '/recommendations') {
      return (
        <motion.div
          key={`recommendations:${currentSearch}`}
          initial={{ opacity: 0 }}
          animate={{ opacity: 1, transition: { duration: 0.2 } }}
          exit={{ opacity: 0, transition: { duration: 0.15 } }}
        >
          <RecommendPage
            onNavigate={navigate}
            onSeedChange={updateSeeds}
            onActiveSnapshot={setActiveSnapshot}
          />
        </motion.div>
      );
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
        {!isReading && <Header onNavigate={navigate} bookshelf={currentPath === '/library'} />}
        {isDemo && <DemoPanel />}
        {storageNotice && (
          <p className="app-container alert alert-warning" role="status">
            {storageNotice}
          </p>
        )}
        {!isDemo && activeSnapshot && snapshotId && activeSnapshot !== snapshotId && (
          <p className="app-container alert alert-warning" role="status">
            Có bộ dữ liệu mới.{' '}
            <button
              className="btn btn-outline"
              type="button"
              onClick={() => navigate('/recommendations')}
            >
              Kiểm tra trên trang Gợi ý rồi bấm Tải dữ liệu mới
            </button>
          </p>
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
        {!isReading && <footer className="app-footer"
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
