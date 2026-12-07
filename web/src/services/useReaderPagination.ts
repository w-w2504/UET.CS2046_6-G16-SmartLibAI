import { useEffect, useLayoutEffect, useRef, useState } from 'react';

const useReaderLayoutEffect = typeof document === 'undefined' ? useEffect : useLayoutEffect;

/** Presentation only: CSS columns keep original paragraph text and IDs intact. */
export function useReaderPagination(chapterKey: string | undefined, fontSize: number) {
  const viewport = useRef<HTMLDivElement>(null);
  const text = useRef<HTMLElement>(null);
  const [spread, setSpread] = useState(0);
  const [layout, setLayout] = useState({ step: 0, spreads: 1, pages: 1, desktop: false, chapterKey: undefined as string | undefined });

  useReaderLayoutEffect(() => { setSpread(0); }, [chapterKey]);

  useReaderLayoutEffect(() => {
    const container = viewport.current;
    const article = text.current;
    if (!container || !article) return;
    let active = true;
    const measure = () => {
      if (!active) return;
      const desktop = window.matchMedia('(min-width: 900px)').matches;
      const style = getComputedStyle(article);
      const gap = parseFloat(style.columnGap) || 0;
      // A rounded width shifts the column boundary a little farther on every spread.
      const step = parseFloat(style.width) + gap;
      const pages = desktop ? Math.max(1, Math.ceil((article.scrollWidth + gap - 2) / (step / 2))) : 1;
      const spreads = Math.ceil(pages / 2);
      setLayout({ step, spreads, pages, desktop, chapterKey });
      setSpread(current => Math.min(current, spreads - 1));
    };
    const observer = new ResizeObserver(measure);
    observer.observe(container);
    observer.observe(article);
    measure();
    void document.fonts.ready.then(measure);
    return () => { active = false; observer.disconnect(); };
  }, [chapterKey, fontSize]);

  return { viewport, text, spread, setSpread, ...layout, measured: !!chapterKey && layout.chapterKey === chapterKey };
}
