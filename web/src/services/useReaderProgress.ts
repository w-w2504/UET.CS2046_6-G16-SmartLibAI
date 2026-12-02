import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import type { ChapterDetail } from '../types/api';
import { readReadingPosition, saveReadingPosition } from './readingPosition';
import { useReaderPagination } from './useReaderPagination';

const useReaderLayoutEffect = typeof document === 'undefined' ? useEffect : useLayoutEffect;
type Pagination = ReturnType<typeof useReaderPagination>;

// Highlights add inline elements; bookmark offsets still refer to the original text.
function textPoint(element: HTMLElement, offset: number): [Node, number] {
  const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
  let node: Node | null;
  let remaining = offset;
  while ((node = walker.nextNode())) {
    const length = node.textContent?.length ?? 0;
    if (remaining <= length) return [node, remaining];
    remaining -= length;
  }
  return [element, element.childNodes.length];
}

export function resumeFontSize(bookId: string, snapshotId?: string, chapterId?: string): number {
  if (typeof window === 'undefined' || new URLSearchParams(window.location.search).get('resume') !== '1') return 18;
  const saved = readReadingPosition(bookId, snapshotId);
  return saved && saved.chapterId === chapterId ? saved.fontSize : 18;
}

export function useReaderProgress({ bookId, chapter, snapshotId, chapterNumber, chapterCount, fixture, fontSize, pagination }: {
  bookId: string; chapter: ChapterDetail | null; snapshotId?: string;
  chapterNumber: number; chapterCount: number; fixture: boolean; fontSize: number; pagination: Pagination;
}) {
  const [restoring, setRestoring] = useState(() => new URLSearchParams(window.location.search).get('resume') === '1');
  const [fontsReady, setFontsReady] = useState(() => typeof document === 'undefined' || document.fonts.status === 'loaded');
  const restored = useRef<string>();
  useEffect(() => {
    let active = true;
    void document.fonts.ready.then(() => { if (active) setFontsReady(true); });
    return () => { active = false; };
  }, []);

  useReaderLayoutEffect(() => {
    const article = pagination.text.current;
    const viewport = pagination.viewport.current;
    if (!chapter || !snapshotId || !article || !viewport || !fontsReady || pagination.step <= 0) return;
    const key = `${snapshotId}:${chapter.chapter_id}`;
    if (restored.current === key) return;
    restored.current = key;
    const params = new URLSearchParams(window.location.search);
    const saved = readReadingPosition(bookId, snapshotId);
    if (params.get('resume') === '1' && saved?.chapterId !== chapter.chapter_id) {
      const page = Number(params.get('page') || '1');
      if (pagination.desktop && Number.isInteger(page) && page > 0) {
        pagination.setSpread(Math.min(Math.floor((page - 1) / 2), pagination.spreads - 1));
      }
    }
    if (params.get('resume') === '1' && saved?.chapterId === chapter.chapter_id) {
      const sameLayout = saved.desktop === pagination.desktop && saved.fontSize === fontSize
        && Math.abs(saved.viewportWidth - viewport.clientWidth) < 2 && Math.abs(saved.viewportHeight - viewport.clientHeight) < 2;
      let target = Math.floor((saved.pageNumber - 1) / 2);
      const paragraph = saved.paragraphId ? document.getElementById(`paragraph-${saved.paragraphId}`) : null;
      if (paragraph && article.contains(paragraph) && (!sameLayout || !pagination.desktop)) {
        const range = document.createRange();
        const length = paragraph.textContent?.length ?? 0;
        range.setStart(...textPoint(paragraph, Math.min(saved.paragraphOffset ?? 0, length)));
        range.setEnd(...textPoint(paragraph, Math.min((saved.paragraphOffset ?? 0) + 1, length)));
        const rect = range.getBoundingClientRect();
        if (pagination.desktop) {
          target = Math.floor((rect.left - viewport.getBoundingClientRect().left + pagination.spread * pagination.step) / pagination.step);
        } else {
          const header = document.querySelector('.reader-topbar')?.getBoundingClientRect().height ?? 0;
          window.scrollTo({ top: Math.max(0, rect.top + window.scrollY - header - 16), behavior: 'instant' });
        }
      }
      if (pagination.desktop) pagination.setSpread(Math.max(0, Math.min(target, pagination.spreads - 1)));
    }
    setRestoring(false);
  }, [bookId, chapter, snapshotId, fontSize, fontsReady, pagination]);

  useEffect(() => {
    if (fixture || restoring || !fontsReady || !chapter || !snapshotId || chapterNumber < 1 || pagination.step <= 0) return;
    const save = () => {
      const article = pagination.text.current, viewport = pagination.viewport.current;
      if (!article || !viewport || article.dataset.chapterId !== chapter.chapter_id) return;
      const bounds = viewport.getBoundingClientRect();
      const header = document.querySelector('.reader-topbar')?.getBoundingClientRect().bottom ?? 0;
      const top = pagination.desktop ? bounds.top : Math.max(bounds.top, header + 16);
      const bottom = pagination.desktop ? bounds.bottom : window.innerHeight;
      if (!pagination.desktop && (bounds.bottom < top || top >= bottom)) return;
      const paragraph = Array.from(article.querySelectorAll<HTMLElement>('p[id]')).find(p =>
        Array.from(p.getClientRects()).some(r => r.bottom > top && r.top < bottom && r.right > bounds.left && r.left < bounds.right));
      let paragraphOffset = 0;
      if (paragraph) {
        const y = Math.max(top + 4, paragraph.getBoundingClientRect().top + 4);
        const caret = document.caretRangeFromPoint?.(bounds.left + 4, Math.min(y, bottom - 2));
        if (caret && paragraph.contains(caret.startContainer)) {
          const before = document.createRange(); before.selectNodeContents(paragraph);
          before.setEnd(caret.startContainer, caret.startOffset); paragraphOffset = before.toString().length;
        }
      }
      saveReadingPosition({ bookId, chapterId: chapter.chapter_id, snapshotId, chapterNumber, chapterCount,
        pageNumber: pagination.desktop ? pagination.spread * 2 + 1 : 1,
        pageCount: pagination.desktop ? pagination.pages : 1, fontSize, desktop: pagination.desktop,
        viewportWidth: viewport.clientWidth, viewportHeight: viewport.clientHeight,
        paragraphId: paragraph?.id.replace(/^paragraph-/, ''), paragraphOffset });
    };
    save();
    let timer: number | undefined;
    const scroll = () => { window.clearTimeout(timer); timer = window.setTimeout(save, 150); };
    window.addEventListener('scroll', scroll, { passive: true });
    window.addEventListener('pagehide', save);
    return () => { window.clearTimeout(timer); window.removeEventListener('scroll', scroll); window.removeEventListener('pagehide', save); };
  }, [bookId, chapter, snapshotId, chapterNumber, chapterCount, fixture, fontSize, fontsReady, restoring, pagination]);

  return restoring;
}
