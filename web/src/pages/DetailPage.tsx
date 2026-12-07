import React, { useState, useEffect, useLayoutEffect, useRef, useCallback } from 'react';
import { BookOpen, Heart, ArrowLeft, Bookmark, BookmarkCheck } from 'lucide-react';
import { motion } from 'framer-motion';
import type { BookDetail, BookDetailResponse, BookSummary } from '../types/api';
import type { DemoBookDetail } from '../services/demoTypes';
import { apiRequest } from '../services/apiClient';
import { isDemo } from '../services/demo';
import { readSavedBookIds, toggleSavedBookId } from '../services/libraryStorage';
import { favoriteBookIds, loadTabState } from '../services/tabStorage';
import { LoadingState, ErrorState } from '../components/ui';
import { BookCover } from '../components/BookCover';
import { COVER_OVERRIDES } from '../data/coverOverrides';
import { SimilarBookshelf } from '../components/SimilarBookshelf';
import { genreLabel, topicLabel } from '../services/taxonomy';
import { removeFavorite, selectPreference } from '../services/preferenceSelection';
import { getSnapshotId, withSnapshot } from '../services/navigation';
import { exploreReturnPath } from '../services/exploreNavigation';

interface DetailPageProps {
  bookId: string;
  initialBook?: BookSummary | null;
  onNavigate: (path: string) => void;
  onSeedChange: () => void;
  onRead?: (book: BookSummary, origin: DOMRect, snapshotId: string | null) => void;
  opening?: boolean;
}

type DetailState = { mode: 'api'; book: BookDetail } | { mode: 'demo'; book: DemoBookDetail };

const useIsomorphicLayoutEffect =
  typeof window !== 'undefined' && typeof document !== 'undefined' ? useLayoutEffect : useEffect;

const detailColumnVariants = {
  hidden: {},
  visible: {
    transition: {
      staggerChildren: 0.06,
      delayChildren: 0.15,
    },
  },
  exit: {
    opacity: 0,
    y: 12,
    transition: { duration: 0.16, ease: 'easeIn' },
  },
};

const detailItemVariants = {
  hidden: { opacity: 0, y: 20 },
  visible: {
    opacity: 1,
    y: 0,
    transition: { duration: 0.36, ease: [0.22, 1, 0.36, 1] },
  },
};

export const DetailPage: React.FC<DetailPageProps> = ({
  bookId,
  initialBook,
  onNavigate,
  onSeedChange,
  onRead,
  opening = false,
}) => {
  const preview = initialBook && initialBook.book_id === bookId ? initialBook : null;
  const [detail, setDetail] = useState<DetailState | null>(null);
  const fullBook = detail?.book ?? null;
  const displayBook = fullBook ?? preview;
  const [loading, setLoading] = useState(() => !preview);
  const [error, setError] = useState<string | null>(null);
  const [isFavorite, setIsFavorite] = useState(() => favoriteBookIds(loadTabState()).includes(bookId));
  const [isSaved, setIsSaved] = useState(() => readSavedBookIds().includes(bookId));
  const [retry, setRetry] = useState(0);
  const [selectionNotice, setSelectionNotice] = useState<string | null>(null);
  const [selecting, setSelecting] = useState(false);
  const [detailSnapshot, setDetailSnapshot] = useState(getSnapshotId);
  const selection = useRef<AbortController | null>(null);
  const mounted = useRef(true);
  const coverStage = useRef<HTMLDivElement>(null);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      selection.current?.abort();
    };
  }, []);

  useIsomorphicLayoutEffect(() => {
    window.scrollTo(0, 0);
  }, [bookId]);

  useEffect(() => {
    if (!fullBook) return;
    const anchor = window.location.hash.slice(1);
    if (anchor === 'book-authors' || anchor === 'book-summary') {
      document.getElementById(anchor)?.scrollIntoView({ block: 'center' });
    }
  }, [fullBook]);

  useEffect(() => {
    let active = true;
    setIsFavorite(favoriteBookIds(loadTabState()).includes(bookId));
    setIsSaved(readSavedBookIds().includes(bookId));

    const fetchDetail = async () => {
      if (!preview) setLoading(true);
      setError(null);
      try {
        if (isDemo) {
          const res = await apiRequest<{ book: DemoBookDetail }>(`/books/${bookId}`);
          if (active) {
            setDetail({ mode: 'demo', book: res.data.book });
            setDetailSnapshot(getSnapshotId());
          }
        } else {
          const res = await apiRequest<BookDetailResponse>(`/books/${bookId}`);
          if (active) {
            setDetail({ mode: 'api', book: res.data.book });
            setDetailSnapshot(res.data.snapshot_id);
          }
        }
      } catch (err: unknown) {
        if (!active) return;
        setError(err instanceof Error ? err.message : 'Không tìm thấy thông tin sách');
      } finally {
        if (active) setLoading(false);
      }
    };

    void fetchDetail();
    return () => { active = false; };
  }, [bookId, retry]);

  const handleBack = useCallback(() => {
    onNavigate(withSnapshot(exploreReturnPath(detailSnapshot), detailSnapshot));
  }, [detailSnapshot, onNavigate]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== 'Escape' || event.defaultPrevented || opening) return;
      const target = event.target as HTMLElement | null;
      if (target && ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)) return;
      event.preventDefault();
      handleBack();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [handleBack, opening]);

  const toggleFavorite = async () => {
    if (!displayBook || !detailSnapshot) return;
    setSelectionNotice(null);
    if (favoriteBookIds(loadTabState()).includes(bookId)) {
      removeFavorite(bookId);
      setIsFavorite(false);
    } else {
      setSelecting(true);
      const abort = new AbortController();
      selection.current = abort;
      const timer = window.setTimeout(() => abort.abort(), 12_000);
      try {
        await selectPreference(displayBook, detailSnapshot, abort.signal);
        if (abort.signal.aborted) return;
        setIsFavorite(true);
      } catch (err) {
        if (!mounted.current) return;
        if (abort.signal.aborted) {
          setSelectionNotice('Chọn sách quá thời gian chờ. Hãy thử lại.');
        } else {
          setSelectionNotice(err instanceof Error ? err.message : 'Chưa chọn được sách. Hãy thử lại.');
        }
      } finally {
        window.clearTimeout(timer);
        if (mounted.current) setSelecting(false);
      }
    }
    onSeedChange();
  };

  if (loading && !displayBook) {
    return (
      <div className="detail-fullscreen" style={{ paddingTop: 48, textAlign: 'center' }}>
        <LoadingState message="Đang tải thông tin sách…" />
      </div>
    );
  }

  if ((error && !displayBook) || !displayBook) {
    return (
      <div className="detail-fullscreen" style={{ paddingTop: 48 }}>
        <ErrorState message={error || 'Không tìm thấy sách'} onRetry={() => setRetry((n) => n + 1)} />
        <button type="button" className="btn btn-outline" onClick={handleBack}>
          <ArrowLeft size={16} aria-hidden="true" /> Quay lại thư viện
        </button>
      </div>
    );
  }

  return (
    <motion.div
      className="detail-fullscreen"
      initial={{ opacity: 1 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0.999, transition: { duration: 0.18 } }}
    >
      <motion.div
        className="detail-back-row"
        initial={{ opacity: 0, x: -8 }}
        animate={{ opacity: 1, x: 0, transition: { duration: 0.24, delay: 0.08 } }}
        exit={{ opacity: 0, transition: { duration: 0.14 } }}
      >
        <button type="button" className="detail-back-btn" onClick={handleBack}>
          <ArrowLeft size={18} aria-hidden="true" />
          <span>Quay lại thư viện</span>
        </button>
      </motion.div>

      <div className="detail-layout">
        {/* Nửa bên trái (45%): Sân khấu sách 3D đứng thẳng, không khung nền */}
        <div ref={coverStage} className="detail-stage-column" style={{ visibility: opening ? 'hidden' : undefined }}>
          <BookCover
            bookId={displayBook.book_id}
            coverUrl={displayBook.cover_url}
            title={displayBook.title}
            variant="3d"
            interactiveTilt
          />
        </div>

        {/* Nửa bên phải (55%): Thông tin biên mục & Tóm tắt AI */}
        <motion.div
          className="detail-info-column"
          variants={detailColumnVariants}
          initial="hidden"
          animate={opening ? { opacity: 0, transition: { duration: 0.2 } } : 'visible'}
          exit="exit"
        >
          <motion.div className="detail-genres" variants={detailItemVariants}>
            {displayBook.genres.map((g) => (
              <span key={g} className="badge badge-sage">{genreLabel(g)}</span>
            ))}
            {displayBook.has_fulltext ? (
              <span className="badge badge-sage">Có toàn văn</span>
            ) : (
              <span className="badge">Chỉ có thông tin sách</span>
            )}
          </motion.div>
          {COVER_OVERRIDES[displayBook.book_id] && (
            COVER_OVERRIDES[displayBook.book_id].sourceUrl ? (
              <a className="cover-attribution" href={COVER_OVERRIDES[displayBook.book_id].sourceUrl}
                target="_blank" rel="noreferrer">{'\u1ea2nh b\u00eca: ' + COVER_OVERRIDES[displayBook.book_id].sourceLabel}</a>
            ) : (
              <span className="cover-attribution">{'\u1ea2nh b\u00eca: ' + COVER_OVERRIDES[displayBook.book_id].sourceLabel}</span>
            )
          )}

          <motion.h1 className="detail-title" variants={detailItemVariants}>
            {displayBook.title}
          </motion.h1>

          <motion.div className="detail-meta" variants={detailItemVariants}>
            <p id="book-authors">
              Tác giả: <strong>{displayBook.authors.join(', ')}</strong>
            </p>
            {fullBook && fullBook.topics.length > 0 && (
              <p>Chủ đề: {fullBook.topics.map(topicLabel).join(', ')}</p>
            )}
          </motion.div>

          <motion.div className="detail-section" variants={detailItemVariants}>
            <h2 className="detail-section-heading">Giới thiệu &amp; Tóm tắt</h2>
            <p id="book-summary" className="detail-summary-text">{displayBook.summary}</p>
            {error && (
              <p className="alert alert-warning" role="status">
                {error}
              </p>
            )}
          </motion.div>

          <motion.div className="detail-cta-row" variants={detailItemVariants}>
            {displayBook.has_fulltext ? (
              <button
                type="button"
                className="btn btn-primary btn-pill detail-cta-primary"
                disabled={opening}
                onClick={() => {
                  const origin = coverStage.current?.querySelector('.book-cover')?.getBoundingClientRect();
                  if (onRead && origin) onRead(displayBook, origin, detailSnapshot);
                  else onNavigate(withSnapshot(`/read/${encodeURIComponent(displayBook.book_id)}`, detailSnapshot));
                }}
              >
                <BookOpen size={18} aria-hidden="true" />
                <span>Đọc ngay</span>
              </button>
            ) : (
              <button
                type="button"
                className="btn btn-primary btn-pill detail-cta-primary"
                disabled
                title="Sách chưa có bản toàn văn đã duyệt"
              >
                <BookOpen size={18} aria-hidden="true" />
                <span>Đọc ngay</span>
              </button>
            )}

            <button
              type="button"
              className="btn btn-outline btn-pill detail-cta-secondary"
              aria-pressed={isSaved}
              onClick={() => setIsSaved(toggleSavedBookId(bookId))}
            >
              {isSaved ? (
                <>
                  <BookmarkCheck size={18} aria-hidden="true" />
                  <span>Đã lưu sách</span>
                </>
              ) : (
                <>
                  <Bookmark size={18} aria-hidden="true" />
                  <span>Lưu sách</span>
                </>
              )}
            </button>
          </motion.div>

          <motion.div className="detail-utility-actions" variants={detailItemVariants}>
            <button
              type="button"
              className={`btn ${isFavorite ? 'btn-primary' : 'btn-outline'}`}
              onClick={() => void toggleFavorite()}
              disabled={selecting}
            >
              <Heart size={16} aria-hidden="true" fill={isFavorite ? 'currentColor' : 'none'} />
              {isFavorite ? 'Bỏ yêu thích' : 'Yêu thích'}
            </button>

            <button
              type="button"
              className="btn btn-outline"
              aria-controls="similar-books"
              disabled={!fullBook || !detailSnapshot || opening}
              onClick={() => {
                document.getElementById('similar-books-title')?.focus({ preventScroll: true });
                document.getElementById('similar-books')?.scrollIntoView({
                  block: 'start', behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth',
                });
              }}
            >
              Sách tương tự
            </button>
          </motion.div>

          {selectionNotice && (
            <p className="alert alert-warning" role="status">
              {selectionNotice}
            </p>
          )}

          {/* Giữ đúng trạng thái nguồn từ dữ liệu, kể cả pending trong C02. */}
          {fullBook && fullBook.sources.length > 0 && (
            <motion.div className="detail-sources" variants={detailItemVariants}>
              <div className="detail-sources-title">Nguồn và quyền sử dụng:</div>
              {fullBook.sources.map((s) => (
                <div key={s.source_id} className="detail-source-item">
                  <strong>
                    {s.content_type === 'metadata'
                      ? 'Thông tin sách'
                      : s.content_type === 'summary'
                        ? 'Mô tả'
                        : s.content_type === 'cover'
                          ? 'Ảnh bìa'
                          : 'Toàn văn'}{' '}
                    ·{' '}
                    {s.rights_status === 'approved'
                      ? 'Đã duyệt'
                      : s.rights_status === 'pending'
                        ? 'Chờ duyệt'
                        : 'Không được duyệt'}
                  </strong>
                  <p>{s.source_note}</p>
                  <p>{s.rights_note}</p>
                  <a href={s.source_url} target="_blank" rel="noopener noreferrer">
                    Xem nguồn
                  </a>
                </div>
              ))}
            </motion.div>
          )}
        </motion.div>
      </div>
      {fullBook && detailSnapshot && <SimilarBookshelf key={`${bookId}:${detailSnapshot}`} book={fullBook}
        snapshotId={detailSnapshot} onNavigate={onNavigate} opening={opening} />}
    </motion.div>
  );
};
