import { useState, type MouseEvent } from 'react';
import { COVER_OVERRIDES } from '../data/coverOverrides';
import { motion, useMotionValue, useReducedMotion, useSpring } from 'framer-motion';

export const BOOK_SPRING = {
  type: 'spring' as const,
  stiffness: 220,
  damping: 28,
  mass: 0.95,
};

interface CoverPalette {
  name: string;
  bg: string;
  spine: string;
  ink: string;
}

const COVER_PALETTES: readonly CoverPalette[] = [
  { name: 'sage', bg: '#DCE6DF', spine: '#C5D3C9', ink: '#2C4A3E' },
  { name: 'terracotta', bg: '#F2DDD3', spine: '#DFC2B4', ink: '#7C3A26' },
  { name: 'dusty-blue', bg: '#DCE4EE', spine: '#C3CFE0', ink: '#284260' },
  { name: 'amber', bg: '#F5E8CD', spine: '#E2D0AB', ink: '#6E4E1E' },
  { name: 'plum', bg: '#EAE0EC', spine: '#D4C5D8', ink: '#4E2F54' },
  { name: 'sand', bg: '#ECE8E1', spine: '#D7D1C7', ink: '#3F3B36' },
];

function hashSeed(input: string): number {
  let hash = 2166136261;
  for (let i = 0; i < input.length; i += 1) {
    hash ^= input.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  hash ^= hash >>> 16;
  hash = Math.imul(hash, 0x85ebca6b);
  hash ^= hash >>> 13;
  hash = Math.imul(hash, 0xc2b2ae35);
  hash ^= hash >>> 16;
  return hash >>> 0;
}

/** Shared by the closed cover and the reader's hardcover edge. */
export function getBookPalette(bookId: string, title = ''): CoverPalette {
  return COVER_PALETTES[hashSeed(bookId || title || 'smartlib') % COVER_PALETTES.length];
}

function CoverMotif({ index }: { index: number }) {
  switch (index % 6) {
    case 0:
      return (
        <svg width="44" height="44" viewBox="0 0 64 64" fill="none" aria-hidden="true">
          <circle cx="32" cy="32" r="20" stroke="currentColor" strokeWidth="1.4" />
          <circle cx="32" cy="32" r="10" stroke="currentColor" strokeWidth="1.2" strokeDasharray="3 3" />
          <circle cx="32" cy="32" r="2.5" fill="currentColor" />
          <path d="M32 7v5M32 52v5M7 32h5M52 32h5" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
        </svg>
      );
    case 1:
      return (
        <svg width="44" height="44" viewBox="0 0 64 64" fill="none" aria-hidden="true">
          <path d="M18 50V30a14 14 0 0 1 28 0v20" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
          <path d="M24 50V31a8 8 0 0 1 16 0v19" stroke="currentColor" strokeWidth="1.2" />
          <line x1="12" y1="50" x2="52" y2="50" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
          <circle cx="32" cy="24" r="2" fill="currentColor" />
        </svg>
      );
    case 2:
      return (
        <svg width="44" height="44" viewBox="0 0 64 64" fill="none" aria-hidden="true">
          <path d="M32 18L13 28l19 10 19-10-19-10Z" stroke="currentColor" strokeWidth="1.4" strokeLinejoin="round" />
          <path d="M18 35l14 7.5L46 35" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round" />
          <path d="M18 42l14 7.5L46 42" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      );
    case 3:
      return (
        <svg width="44" height="44" viewBox="0 0 64 64" fill="none" aria-hidden="true">
          <path d="M32 12c3 11 9 17 20 20-11 3-17 9-20 20-3-11-9-17-20-20 11-3 17-9 20-20Z" stroke="currentColor" strokeWidth="1.4" strokeLinejoin="round" />
          <circle cx="32" cy="32" r="2.2" fill="currentColor" />
        </svg>
      );
    case 4:
      return (
        <svg width="44" height="44" viewBox="0 0 64 64" fill="none" aria-hidden="true">
          <path d="M16 38a16 16 0 0 1 32 0" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
          <path d="M23 38a9 9 0 0 1 18 0" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" />
          <line x1="12" y1="38" x2="52" y2="38" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
          <line x1="18" y1="45" x2="46" y2="45" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" />
          <line x1="25" y1="51" x2="39" y2="51" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" />
        </svg>
      );
    default:
      return (
        <svg width="44" height="44" viewBox="0 0 64 64" fill="none" aria-hidden="true">
          <rect x="17" y="17" width="22" height="22" rx="2" stroke="currentColor" strokeWidth="1.35" />
          <rect x="25" y="25" width="22" height="22" rx="2" stroke="currentColor" strokeWidth="1.35" />
          <circle cx="32" cy="32" r="2.2" fill="currentColor" />
        </svg>
      );
  }
}

export interface BookCoverProps {
  bookId?: string;
  url?: string | null;
  coverUrl?: string | null;
  title: string;
  variant?: 'flat' | '3d';
  interactiveTilt?: boolean;
  decorative?: boolean;
  className?: string;
}

export function BookCover({
  bookId,
  url,
  coverUrl,
  title,
  variant = 'flat',
  interactiveTilt = false,
  decorative = false,
  className = '',
}: BookCoverProps) {
  const candidateSource = (COVER_OVERRIDES[bookId ?? '']?.url ?? coverUrl ?? url)?.trim();
  // Explicit local overrides may use SVG during the generated-cover pilot.
  // Remote catalog pointers stay fallback.
  const source = candidateSource && /^\/covers\/[A-Za-z0-9_-]+\.(?:webp|svg)$/.test(candidateSource)
    ? candidateSource : null;
  const [failedSource, setFailedSource] = useState<string>();
  const [loadedSource, setLoadedSource] = useState<string>();
  const hasImage = Boolean(source && source !== failedSource);
  const prefersReducedMotion = useReducedMotion();

  const seed = hashSeed(bookId || title || 'smartlib');
  const palette = getBookPalette(bookId || '', title);
  const motifIndex = (seed >>> 3) % 6;
  const sharedLayoutId = bookId ? `book-cover-${bookId}` : undefined;

  const rawTiltY = useMotionValue(0);
  const rawTiltX = useMotionValue(0);
  const tiltY = useSpring(rawTiltY, { stiffness: 180, damping: 24, mass: 0.6 });
  const tiltX = useSpring(rawTiltX, { stiffness: 180, damping: 24, mass: 0.6 });

  const handleMouseMove = (event: MouseEvent<HTMLDivElement>) => {
    if (variant !== '3d' || !interactiveTilt || prefersReducedMotion) return;
    const rect = event.currentTarget.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const nx = ((event.clientX - rect.left) / rect.width - 0.5) * 2;
    const ny = ((event.clientY - rect.top) / rect.height - 0.5) * 2;
    rawTiltY.set(Math.max(-1, Math.min(1, nx)) * 8);
    rawTiltX.set(Math.max(-1, Math.min(1, -ny)) * 3.5);
  };

  const handleMouseLeave = () => {
    rawTiltY.set(0);
    rawTiltX.set(0);
  };

  const renderFrontContent = () => {
    if (hasImage && source) {
      return (
        <img
          src={source}
          alt={decorative ? '' : title}
          loading={variant === '3d' ? 'eager' : 'lazy'}
          decoding="async"
          onLoad={() => setLoadedSource(source)}
          onError={() => setFailedSource(source)}
          style={{ opacity: loadedSource === source ? 1 : 0, transition: prefersReducedMotion ? 'none' : 'opacity 180ms ease-out' }}
          className="book-cover-img"
        />
      );
    }

    return (
      <div
        className="book-cover-typo"
        style={{ backgroundColor: palette.bg, color: palette.ink }}
      >
        <div className="book-cover-title-slot">
          <span
            className="book-cover-title"
            aria-hidden={decorative || undefined}
          >
            {title}
          </span>
        </div>
        <div className="book-cover-motif-slot">
          <CoverMotif index={motifIndex} />
        </div>
      </div>
    );
  };

  if (variant === '3d') {
    const spineStyle = hasImage && source
      ? { backgroundImage: `url("${source.replace(/"/g, '\\"')}")` }
      : { backgroundColor: palette.spine };

    return (
      <motion.div
        layoutId={sharedLayoutId}
        transition={{ layout: BOOK_SPRING }}
        className={`book-cover book-cover-3d-wrap ${className}`.trim()}
        onMouseMove={handleMouseMove}
        onMouseLeave={handleMouseLeave}
      >
        <div className="book-cover-ground-shadow" aria-hidden="true" />
        <motion.div
          style={{
            width: '100%',
            height: '100%',
            transformStyle: 'preserve-3d',
            ...(interactiveTilt && !prefersReducedMotion
              ? { rotateY: tiltY, rotateX: tiltX }
              : {}),
          }}
        >
          <motion.div
            className="book-cover-3d-volume"
            initial={{ rotateY: 0, rotateX: 0, rotateZ: 0 }}
            animate={{ rotateY: -18, rotateX: 0, rotateZ: 0 }}
            exit={{
              rotateY: 0,
              rotateX: 0,
              rotateZ: 0,
              transition: { duration: 0.18, ease: 'easeInOut' },
            }}
            transition={BOOK_SPRING}
          >
            <div
              className="book-cover-3d-back"
              aria-hidden="true"
              style={{ backgroundColor: hasImage ? '#44403C' : palette.spine }}
            />
            <div className="book-cover-3d-pages" aria-hidden="true" />
            <div className="book-cover-3d-pages-top" aria-hidden="true" />
            <div className="book-cover-3d-pages-bottom" aria-hidden="true" />
            <div
              className={`book-cover-3d-spine ${hasImage ? 'has-image' : ''}`}
              aria-hidden="true"
              style={spineStyle}
            />
            <div className="book-cover-3d-front">
              <div
                className={`book-cover-3d-front-spine ${hasImage ? 'has-image' : ''}`}
                aria-hidden="true"
                style={hasImage ? undefined : { backgroundColor: palette.spine }}
              />
              {renderFrontContent()}
            </div>
          </motion.div>
        </motion.div>
      </motion.div>
    );
  }

  return (
    <motion.div
      layoutId={sharedLayoutId}
      transition={{ layout: BOOK_SPRING }}
      className={`book-cover book-cover-flat ${className}`.trim()}
    >
      <div className="book-cover-face">
        <div className="book-cover-crease" aria-hidden="true" />
        {renderFrontContent()}
      </div>
    </motion.div>
  );
}
