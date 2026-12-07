import { useCallback, useEffect, useRef } from 'react';
import type { RefObject } from 'react';
import type { ChapterDetailResponse } from '../types/api';
import { getReaderChapter } from './readerClient';

/** Bounded session cache; only validated client responses are reused. */
export function useReaderPrefetch({ bookId, snapshotId, nextChapterId, chapterId, desktop, fraction, viewport, ready, fixture }: {
  bookId: string; snapshotId?: string; nextChapterId?: string; chapterId?: string; desktop: boolean;
  fraction: number; viewport: RefObject<HTMLDivElement>; ready: boolean; fixture: boolean;
}) {
  const cache = useRef(new Map<string, ChapterDetailResponse>());
  const pending = useRef(new Map<string, { controller: AbortController; promise: Promise<ChapterDetailResponse> }>());
  const key = useCallback((id: string, sid: string) => `${bookId}:${sid}:${id}:${fixture}`, [bookId, fixture]);
  const load = useCallback((id: string, sid: string, signal: AbortSignal) => {
    const token = key(id, sid);
    const saved = cache.current.get(token);
    if (saved) return Promise.resolve(saved);
    const request = pending.current.get(token);
    if (request) return request.promise;
    return getReaderChapter(bookId, id, sid, signal, fixture);
  }, [bookId, fixture, key]);
  useEffect(() => () => {
    pending.current.forEach(item => item.controller.abort()); pending.current.clear(); cache.current.clear();
  }, [bookId, snapshotId, fixture]);
  useEffect(() => {
    if (!ready || !nextChapterId || !snapshotId || desktop !== window.matchMedia('(min-width: 900px)').matches) return;
    const token = key(nextChapterId, snapshotId);
    const prefetch = () => {
      if (cache.current.has(token) || pending.current.has(token)) return;
      const controller = new AbortController();
      const promise = getReaderChapter(bookId, nextChapterId, snapshotId, controller.signal, fixture);
      pending.current.set(token, { controller, promise });
      void promise.then(value => {
        if (controller.signal.aborted) return;
        if (cache.current.size >= 2) cache.current.delete(cache.current.keys().next().value!);
        cache.current.set(token, value);
      }).catch(() => { /* Prefetch errors remain silent; explicit loading retries normally. */ })
        .finally(() => pending.current.delete(token));
    };
    const checkScroll = () => {
      const bounds = viewport.current?.getBoundingClientRect();
      if (bounds && (window.innerHeight - bounds.top) / bounds.height >= 0.7) prefetch();
    };
    if (desktop) { if (fraction >= 0.7) prefetch(); }
    else { checkScroll(); window.addEventListener('scroll', checkScroll, { passive: true }); }
    return () => window.removeEventListener('scroll', checkScroll);
  }, [bookId, snapshotId, nextChapterId, chapterId, desktop, fraction, viewport, ready, fixture, key]);
  return load;
}
