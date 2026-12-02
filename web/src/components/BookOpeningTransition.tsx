import { useLayoutEffect, useRef, useState } from 'react';
import { LayoutGroup, motion, useReducedMotion } from 'framer-motion';
import type { CSSProperties } from 'react';
import type { BookSummary } from '../types/api';
import { BookCover, getBookPalette } from './BookCover';
import '../styles/reader.css';

export interface ReadingTransition {
  book: BookSummary;
  origin: { left: number; top: number; width: number; height: number };
  snapshotId: string | null;
  phase: 'opening' | 'waiting' | 'ready';
}

/** Stays above both routes until the reader has content or a recoverable error. */
export function BookOpeningTransition({ transition, onOpened, onFinished }: {
  transition: ReadingTransition;
  onOpened: () => void;
  onFinished: () => void;
}) {
  const reducedMotion = useReducedMotion();
  const opened = useRef(false);
  const target = useRef<HTMLDivElement>(null);
  const [geometry, setGeometry] = useState<{ left: number; top: number; width: number; height: number }>();
  const { book, origin, phase } = transition;
  // Read the same CSS geometry as ReaderPage, including its responsive breakpoints.
  // This also avoids a mismatched spread when the viewport changes during opening.
  useLayoutEffect(() => {
    const element = target.current;
    if (!element) return;
    const measure = () => {
      const rect = element.getBoundingClientRect();
      setGeometry({ left: rect.left + rect.width / 2, top: rect.top, width: rect.width / 2, height: rect.height });
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    window.addEventListener('resize', measure);
    return () => { observer.disconnect(); window.removeEventListener('resize', measure); };
  }, []);
  const palette = getBookPalette(book.book_id, book.title);
  const finishOpening = () => {
    if (opened.current) return;
    opened.current = true;
    onOpened();
  };

  return <motion.div className="book-opening-overlay" data-phase={phase} role="status" aria-live="polite"
    initial={{ opacity: 1 }} animate={{ opacity: phase === 'ready' ? 0 : 1 }}
    transition={{ duration: reducedMotion ? 0 : 0.2 }}
    onAnimationComplete={() => { if (phase === 'ready') onFinished(); }}>
    <span className="sr-only">Đang mở {book.title}…</span>
    <motion.div className="book-opening-backdrop" initial={{ opacity: 0 }} animate={{ opacity: 1 }}
      transition={{ duration: reducedMotion ? 0 : 0.2 }} />
    <div ref={target} className="book-opening-target" aria-hidden="true" />
    {geometry && <motion.div className="book-opening-volume" aria-hidden="true"
      style={{ ...geometry, '--book-edge': palette.spine } as CSSProperties}
      initial={{ x: origin.left - geometry.left, y: origin.top - geometry.top,
        scaleX: origin.width / geometry.width, scaleY: origin.height / geometry.height }}
      animate={{ x: 0, y: 0, scaleX: 1, scaleY: 1 }}
      transition={{ duration: reducedMotion ? 0 : 0.42, ease: [0.22, 1, 0.36, 1] }}>
      <div className="book-opening-right" />
      <motion.div className="book-opening-cover" style={{ transformOrigin: 'left center' }}
        initial={{ rotateY: 0 }} animate={{ rotateY: -180 }}
        transition={{ duration: reducedMotion ? 0 : 0.65, delay: reducedMotion ? 0 : 0.18,
          ease: [0.4, 0, 0.2, 1] }} onAnimationComplete={finishOpening}>
        <div className="book-opening-face">
          <LayoutGroup id="opening-cover"><BookCover bookId={book.book_id} title={book.title}
            coverUrl={book.cover_url} decorative /></LayoutGroup>
        </div>
        <div className="book-opening-inside" />
      </motion.div>
      <motion.div className="book-opening-gutter" initial={{ opacity: 0 }} animate={{ opacity: 1 }}
        transition={{ delay: reducedMotion ? 0 : 0.65, duration: 0.15 }} />
    </motion.div>}
    {phase === 'waiting' && <p className="book-opening-status">Đang chuẩn bị trang sách…</p>}
  </motion.div>;
}
