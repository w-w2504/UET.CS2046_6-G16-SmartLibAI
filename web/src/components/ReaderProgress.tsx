import { useEffect, useState, type RefObject } from 'react';

/** Presentation only: scrolling this meter must not rerender the storage hooks. */
export function ReaderProgress({ viewport, chapterKey, position, chapterCount, mobile, spread, pages }: {
  viewport: RefObject<HTMLDivElement>;
  chapterKey?: string;
  position: number;
  chapterCount: number;
  mobile: boolean;
  spread: number;
  pages: number;
}) {
  const [scrollFraction, setScrollFraction] = useState(0);
  useEffect(() => {
    const element = viewport.current;
    if (!mobile || !chapterKey || !element) return;
    const measure = () => {
      const bounds = element.getBoundingClientRect();
      const header = document.querySelector('.reader-topbar')?.getBoundingClientRect().bottom ?? 0;
      const available = Math.max(1, window.innerHeight - header - 96);
      const distance = Math.max(0, bounds.height - available);
      setScrollFraction(distance === 0 ? 1 : Math.max(0, Math.min(1, (header - bounds.top) / distance)));
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    window.addEventListener('scroll', measure, { passive: true });
    window.addEventListener('resize', measure);
    return () => { observer.disconnect(); window.removeEventListener('scroll', measure); window.removeEventListener('resize', measure); };
  }, [mobile, chapterKey, viewport]);

  const fraction = mobile ? scrollFraction : Math.min(pages, spread * 2 + 2) / pages;
  const progress = chapterKey && chapterCount ? Math.round((Math.max(0, position) + fraction) / chapterCount * 100) : 0;
  return <div className="reader-reading-progress">
    <progress className="reader-progress" max={100} value={progress} aria-label="Tiến độ đọc sách theo chương" />
    <span aria-hidden="true">{progress}%</span>
  </div>;
}
