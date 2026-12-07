import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from 'react';
import { createPortal } from 'react-dom';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { ArrowLeft, ArrowRight, ChevronLeft, ChevronRight, List, Moon, Sparkles, Sun, X } from 'lucide-react';
import type { BookDetailResponse, BookSummary, ChapterDetail, ChapterSummary, Citation, Highlight } from '../types/api';
import { recordReading } from '../services/libraryStorage';
import { getReaderChapter, getReaderChapters } from '../services/readerClient';
import { apiRequest } from '../services/apiClient';
import { useReaderPagination } from '../services/useReaderPagination';
import { resumeFontSize, useReaderProgress } from '../services/useReaderProgress';
import { useReaderJournal } from '../services/readerJournal';
import { useReaderPrefetch } from '../services/useReaderPrefetch';
import { useReaderQA } from '../services/useReaderQA';
import { AnnotatedParagraph, ReaderAnnotationToolbar } from '../components/ReaderAnnotations';
import { ReaderRibbon } from '../components/ReaderRibbon';
import { getBookPalette } from '../components/BookCover';
import { ReaderAssistantPanel, useReaderConversation } from '../components/ReaderAssistantPanel';
import '../styles/reader.css';
import '../styles/reader-journal.css';

interface ReaderPageProps {
  bookId: string;
  chapterId?: string;
  chunkId?: string;
  snapshotId?: string;
  fixture?: boolean;
  book?: BookSummary | null;
  onReady?: () => void;
  onNavigate: (path: string, bookPreview?: BookSummary) => void;
}

function message(error: unknown): string {
  return error instanceof Error ? error.message : 'Chưa tải được dữ liệu. Bạn có thể thử lại.';
}

export function ReaderPage(props: ReaderPageProps) {
  return <ReaderSession key={`${props.bookId}:${props.snapshotId ?? 'active'}:${props.fixture ?? false}`} {...props} />;
}

function ReaderSession({ bookId, chapterId, chunkId, snapshotId, fixture = false, book, onReady, onNavigate }: ReaderPageProps) {
  const [chapters, setChapters] = useState<ChapterSummary[]>([]);
  const [pinnedSnapshot, setPinnedSnapshot] = useState(snapshotId);
  const [tocLoading, setTocLoading] = useState(true);
  const [tocError, setTocError] = useState<string | null>(null);
  const [tocAttempt, setTocAttempt] = useState(0);
  const [tocExpanded, setTocExpanded] = useState(false);
  const [chapter, setChapter] = useState<ChapterDetail | null>(null);
  const [highlight, setHighlight] = useState<Highlight | null>(null);
  const [citationJump, setCitationJump] = useState(0);
  const shownCitation = useRef<string>();
  const [chapterLoading, setChapterLoading] = useState(false);
  const [chapterError, setChapterError] = useState<string | null>(null);
  const [chapterAttempt, setChapterAttempt] = useState(0);
  const tocOperation = useRef(0);
  const chapterOperation = useRef(0);
  const [metadata, setMetadata] = useState<BookSummary | null>(book ?? null);
  const [fontSize, setFontSize] = useState(() => resumeFontSize(bookId, snapshotId, chapterId));
  const [tone, setTone] = useState<'cream' | 'sepia' | 'night'>('cream');
  const [assistantOpen, setAssistantOpen] = useState(false);
  const [qaAvailability, setQAAvailability] = useState<'checking' | 'available' | 'unavailable' | 'error'>('checking');
  const [qaCheck, setQACheck] = useState(0);
  const qa = useReaderQA(bookId, pinnedSnapshot, chapterId);
  const conversation = useReaderConversation(qa);
  const [closing, setClosing] = useState(false);
  const [mobile, setMobile] = useState(() => typeof document !== 'undefined' && window.matchMedia('(max-width: 899px)').matches);
  const reducedMotion = useReducedMotion();
  const assistantTrigger = useRef<HTMLButtonElement>(null);
  const assistantPanel = useRef<HTMLElement>(null);
  const tocTrigger = useRef<HTMLButtonElement>(null);
  const tocPanel = useRef<HTMLElement>(null);
  const pagination = useReaderPagination(chapter?.chapter_id, fontSize);
  const journal = useReaderJournal(bookId, chapterId, pinnedSnapshot);
  const nextChapter = chapters[chapters.findIndex(item => item.chapter_id === chapterId) + 1];
  const loadChapter = useReaderPrefetch({ bookId, snapshotId: pinnedSnapshot, chapterId,
    nextChapterId: nextChapter?.chapter_id, desktop: pagination.desktop,
    fraction: Math.min(pagination.pages, pagination.spread * 2 + 2) / pagination.pages,
    viewport: pagination.viewport, ready: !!chapter && chapter.chapter_id === chapterId && !chapterLoading, fixture });

  useEffect(() => {
    const query = window.matchMedia('(max-width: 899px)');
    const update = () => setMobile(query.matches);
    query.addEventListener('change', update);
    return () => query.removeEventListener('change', update);
  }, []);

  // Metadata is optional presentation context; chapter loading never depends on it.
  useEffect(() => {
    if (book || fixture || !pinnedSnapshot) return;
    const controller = new AbortController();
    apiRequest<BookDetailResponse>(`/books/${encodeURIComponent(bookId)}?snapshot_id=${encodeURIComponent(pinnedSnapshot)}`,
      { signal: controller.signal }).then(({ data }) => {
      if (!controller.signal.aborted && data.snapshot_id === pinnedSnapshot && data.book.book_id === bookId) setMetadata(data.book);
    }).catch(() => { /* Reading remains available when optional metadata cannot load. */ });
    return () => controller.abort();
  }, [bookId, book, pinnedSnapshot, fixture]);

  useEffect(() => {
    if (!assistantOpen || fixture || !pinnedSnapshot) return;
    const controller = new AbortController();
    setQAAvailability('checking');
    const timer = window.setTimeout(() => {
      controller.abort();
      setQAAvailability('error');
    }, 12_000);
    const params = new URLSearchParams({ snapshot_id: pinnedSnapshot });
    apiRequest<BookDetailResponse>(`/books/${encodeURIComponent(bookId)}?${params}`,
      { signal: controller.signal, cache: 'no-store' }).then(({ data }) => {
      if (controller.signal.aborted) return;
      if (data.snapshot_id !== pinnedSnapshot || data.book.book_id !== bookId) throw new Error();
      setQAAvailability(data.book.rag_available ? 'available' : 'unavailable');
    }).catch(() => {
      if (!controller.signal.aborted) setQAAvailability('error');
    }).finally(() => window.clearTimeout(timer));
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [assistantOpen, bookId, pinnedSnapshot, fixture, qaCheck]);

  function pathFor(id: string, sid = pinnedSnapshot): string {
    const params = new URLSearchParams();
    if (sid) params.set('snapshot_id', sid);
    if (fixture && import.meta.env.DEV) params.set('reader_fixture', '1');
    return `/read/${encodeURIComponent(bookId)}/${encodeURIComponent(id)}?${params}`;
  }

  useEffect(() => {
    const operation = ++tocOperation.current;
    const controller = new AbortController();
    setTocLoading(true);
    setTocError(null);
    getReaderChapters(bookId, snapshotId, controller.signal, fixture).then(data => {
      if (controller.signal.aborted || operation !== tocOperation.current) return;
      setChapters(data.items);
      setPinnedSnapshot(data.snapshot_id);
    }).catch(error => {
      if (!controller.signal.aborted && operation === tocOperation.current) setTocError(message(error));
    }).finally(() => {
      if (!controller.signal.aborted && operation === tocOperation.current) setTocLoading(false);
    });
    return () => { ++tocOperation.current; controller.abort(); };
  }, [bookId, snapshotId, fixture, tocAttempt]);

  useEffect(() => {
    if (!tocLoading && !tocError && chapters.length && pinnedSnapshot &&
        (!chapterId || !chapters.some(item => item.chapter_id === chapterId))) {
      onNavigate(pathFor(chapters[0].chapter_id, pinnedSnapshot));
    }
  });

  useEffect(() => {
    const operation = ++chapterOperation.current;
    const controller = new AbortController();
    setChapter(null);
    setHighlight(null);
    setChapterError(null);
    setChapterLoading(false);
    if (!chapterId || !pinnedSnapshot || tocLoading || tocError) return () => controller.abort();
    if (!chapters.some(item => item.chapter_id === chapterId)) {
      setChapterError('Không tìm thấy chương trong sách và phiên bản đang đọc.');
      return () => controller.abort();
    }
    setChapterLoading(true);
    const request = chunkId
      ? getReaderChapter(bookId, chapterId, pinnedSnapshot, controller.signal, fixture, chunkId)
      : loadChapter(chapterId, pinnedSnapshot, controller.signal);
    request.then(data => {
      if (controller.signal.aborted || operation !== chapterOperation.current) return;
      setChapter(data.chapter);
      setHighlight(chunkId ? data.highlight : null);
      if (!fixture) recordReading({ bookId, chapterId, chapterTitle: data.chapter.title });
    }).catch(error => {
      if (!controller.signal.aborted && operation === chapterOperation.current) setChapterError(message(error));
    }).finally(() => {
      if (!controller.signal.aborted && operation === chapterOperation.current) setChapterLoading(false);
    });
    return () => { ++chapterOperation.current; controller.abort(); };
  }, [bookId, chapterId, chunkId, pinnedSnapshot, fixture, chapters, tocLoading, tocError, chapterAttempt, loadChapter]);

  const position = chapters.findIndex(item => item.chapter_id === chapterId);
  const selected = chapters[position];
  const visibleChapter = chapter && chapter.chapter_id === chapterId && chapter.book_id === bookId ? chapter : null;
  const citation = chunkId && highlight?.chunk_id === chunkId ? highlight : null;
  const restoringPosition = useReaderProgress({ bookId, chapter: visibleChapter, snapshotId: pinnedSnapshot,
    chapterNumber: position + 1, chapterCount: chapters.length, fixture, fontSize, pagination });

  useLayoutEffect(() => {
    if (!citation || chapterLoading || restoringPosition) {
      shownCitation.current = undefined;
      return;
    }
    const key = `${citation.chunk_id}:${citationJump}`;
    const viewport = pagination.viewport.current;
    const article = pagination.text.current;
    const passage = article?.querySelector('.reader-citation-highlight');
    if (shownCitation.current === key || !viewport || !passage || !pagination.measured || pagination.step <= 0) return;
    const rect = Array.from(passage.getClientRects()).find(item => item.width > 0 && item.height > 0);
    if (!rect) return;
    shownCitation.current = key;
    if (pagination.desktop) {
      const left = rect.left - viewport.getBoundingClientRect().left + pagination.spread * pagination.step;
      const spread = Math.floor((left + 1) / pagination.step);
      pagination.setSpread(Math.max(0, Math.min(pagination.spreads - 1, spread)));
    } else {
      const header = document.querySelector('.reader-topbar')?.getBoundingClientRect().height ?? 0;
      window.scrollTo({ top: Math.max(0, rect.top + window.scrollY - header - 16), behavior: 'instant' });
    }
  }, [citation, citationJump, chapterLoading, pagination, restoringPosition]);

  useEffect(() => {
    if (tocError || (!tocLoading && (chapters.length === 0 || chapterError || (visibleChapter && !chapterLoading)))) onReady?.();
  }, [tocError, tocLoading, chapters.length, chapterError, visibleChapter, chapterLoading, onReady]);

  function turnPage(direction: -1 | 1) {
    if (tocLoading || chapterLoading || !visibleChapter) return;
    const next = pagination.spread + direction;
    if (pagination.desktop && next >= 0 && next < pagination.spreads) {
      pagination.setSpread(next);
      return;
    }
    const target = chapters[position + direction];
    if (target) onNavigate(pathFor(target.chapter_id));
  }

  useEffect(() => {
    const keydown = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || closing) return;
      if (event.key === 'Escape') {
        if (assistantOpen) { setAssistantOpen(false); assistantTrigger.current?.focus(); }
        if (tocExpanded) { setTocExpanded(false); tocTrigger.current?.focus(); }
        return;
      }
      const target = event.target as HTMLElement;
      if (tocExpanded || assistantPanel.current?.contains(target) || target.isContentEditable || target.closest('input, textarea, select, button, a, [role="dialog"]')) return;
      if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
        event.preventDefault();
        turnPage(event.key === 'ArrowLeft' ? -1 : 1);
      }
    };
    window.addEventListener('keydown', keydown);
    return () => window.removeEventListener('keydown', keydown);
  });

  useEffect(() => {
    if (!tocExpanded) return;
    const dismiss = (event: PointerEvent) => {
      if (!tocPanel.current?.contains(event.target as Node) && !tocTrigger.current?.contains(event.target as Node)) setTocExpanded(false);
    };
    document.addEventListener('pointerdown', dismiss);
    return () => document.removeEventListener('pointerdown', dismiss);
  }, [tocExpanded]);

  useEffect(() => {
    if (!assistantOpen) return;
    const panel = assistantPanel.current;
    panel?.querySelector<HTMLButtonElement>('button')?.focus({ preventScroll: true });
  }, [assistantOpen]);

  const closeAssistant = () => { setAssistantOpen(false); assistantTrigger.current?.focus(); };
  function openCitation(source: Citation) {
    const params = new URLSearchParams({ snapshot_id: source.snapshot_id, chunk_id: source.chunk_id });
    const path = `/read/${encodeURIComponent(bookId)}/${encodeURIComponent(source.chapter_id)}?${params}`;
    closeAssistant();
    onNavigate(path);
    setCitationJump(value => value + 1);
    if (chunkId === source.chunk_id && chapterError) setChapterAttempt(value => value + 1);
  }
  const title = metadata?.title || (fixture ? 'Sổ tay thư viện' : 'Đọc sách');
  const palette = getBookPalette(bookId, title);
  const firstPage = pagination.spread * 2 + 1;
  const previousDisabled = chapterLoading || !visibleChapter || (position <= 0 && pagination.spread === 0);
  const nextDisabled = chapterLoading || !visibleChapter ||
    (position === chapters.length - 1 && (!pagination.desktop || pagination.spread === pagination.spreads - 1));

  const tocToggle = <button ref={tocTrigger} type="button" className="reader-tool reader-toc-toggle" aria-expanded={tocExpanded}
    aria-label="Mục lục" aria-controls="reader-chapters" onClick={() => setTocExpanded(value => !value)}><List size={17} aria-hidden="true" /><span>Mục lục</span></button>;
  const aiToggle = <button ref={assistantTrigger} type="button" className="reader-ai-toggle" aria-expanded={assistantOpen}
    aria-controls="reader-assistant" onClick={() => { setTocExpanded(false); setAssistantOpen(value => !value); }}>
    <Sparkles size={16} aria-hidden="true" /><span>Libby</span></button>;
  const toc = <aside ref={tocPanel} className="reader-toc-popover" aria-label="Mục lục sách" hidden={!tocExpanded}>
    <div className="reader-toc-heading"><h2>Mục lục</h2><button type="button" className="reader-tool" aria-label="Đóng mục lục"
      onClick={() => { setTocExpanded(false); tocTrigger.current?.focus(); }}><X size={18} /></button></div>
    <nav id="reader-chapters" aria-label="Danh sách chương">
      {chapters.map(item => <button type="button" key={item.chapter_id}
        className={`reader-chapter-link ${item.chapter_id === chapterId ? 'is-current' : ''}`}
        aria-current={item.chapter_id === chapterId ? 'page' : undefined}
        onClick={() => { onNavigate(pathFor(item.chapter_id)); setTocExpanded(false); tocTrigger.current?.focus(); }}>
        <span className="reader-chapter-number">Mục {item.order_no}</span><span>{item.title}</span></button>)}
    </nav>
  </aside>;
  const chapterNavigation = <nav className="reader-chapter-navigation" aria-label="Chuyển chương">
    <button type="button" className="reader-tool" disabled={position <= 0 || tocLoading}
      onClick={() => onNavigate(pathFor(chapters[position - 1].chapter_id))}><ArrowLeft size={16} aria-hidden="true" /> Mục trước</button>
    <p className="reader-page-label" aria-live="polite">
      {`Mục ${position >= 0 ? position + 1 : '—'}/${chapters.length || '—'}`}
      {pagination.desktop && visibleChapter && ` · Trang ${firstPage}${firstPage < pagination.pages ? `–${firstPage + 1}` : ''}/${pagination.pages}`}
    </p>
    <button type="button" className="reader-tool" disabled={position < 0 || position === chapters.length - 1 || tocLoading}
      onClick={() => onNavigate(pathFor(chapters[position + 1].chapter_id))}>Mục sau <ArrowRight size={16} aria-hidden="true" /></button>
  </nav>;

  return (
    <motion.div className={`reader-page reader-studio${assistantOpen ? ' has-assistant' : ''}`} data-tone={tone}
      style={{ '--book-edge': palette.spine, '--reader-font-size': `${fontSize}px` } as CSSProperties}
      initial={false} animate={{ opacity: closing ? 0 : 1 }}
      transition={{ duration: reducedMotion ? 0 : 0.22 }}
      onAnimationComplete={() => {
        if (!closing) return;
        const params = pinnedSnapshot ? `?snapshot_id=${encodeURIComponent(pinnedSnapshot)}` : '';
        onNavigate(`/books/${encodeURIComponent(bookId)}${params}`, metadata ?? undefined);
      }}>
      <header className="reader-topbar">
        <button type="button" className="reader-tool reader-back" disabled={closing} onClick={() => setClosing(true)}>
          <ArrowLeft size={18} aria-hidden="true" /><span>Quay lại sách</span>
        </button>
        <div className="reader-book-context" title={`${title} · ${selected?.title || 'Đang mở sách'}`}>
          <strong>{title}</strong><span>{selected?.title || 'Đang mở sách'}</span>
        </div>
        <div className="reader-toolbar" aria-label="Tùy chỉnh trình đọc">
          <div className="reader-font-controls" role="group" aria-label="Cỡ chữ">
            <button type="button" className="reader-tool" aria-label="Giảm cỡ chữ" disabled={fontSize <= 16}
              onClick={() => setFontSize(value => Math.max(16, value - 2))}>Aa<span aria-hidden="true">−</span></button>
            <output className="reader-font-value" aria-live="polite">{fontSize}px</output>
            <button type="button" className="reader-tool" aria-label="Tăng cỡ chữ" disabled={fontSize >= 28}
              onClick={() => setFontSize(value => Math.min(28, value + 2))}>Aa<span aria-hidden="true">+</span></button>
          </div>
          <div className="reader-tones" role="group" aria-label="Màu trang giấy">
            {(['cream', 'sepia', 'night'] as const).map(value => <button type="button" key={value}
              className={`reader-tool reader-tone reader-tone-${value}`} aria-pressed={tone === value}
              aria-label={{ cream: 'Giấy kem', sepia: 'Giấy sepia', night: 'Ban đêm' }[value]} onClick={() => setTone(value)}>
              {value === 'night' ? <Moon size={15} aria-hidden="true" /> : <Sun size={15} aria-hidden="true" />}
            </button>)}
          </div>
          {!mobile && aiToggle}
        </div>
      </header>
      {fixture && import.meta.env.DEV && <div className="alert alert-info" role="status">
        Dữ liệu mẫu phát triển — chưa phải sách thật hoặc kết quả nghiệm thu API.
      </div>}
      <div className="reader-workspace">
        <div className="reader-reading-area">
          <motion.div className="reader-book-stage" layout="position"
            transition={{ layout: { duration: reducedMotion ? 0 : 0.28, ease: [0.22, 1, 0.36, 1] } }}>
            {!mobile && <>{tocToggle}{toc}</>}
            <button type="button" className="reader-page-arrow reader-page-arrow-prev" aria-label="Trang trước" disabled={previousDisabled}
              onClick={() => turnPage(-1)}><ChevronLeft size={24} aria-hidden="true" /></button>
            <motion.section className="reader-hardcover" aria-label="Trang sách đang mở" aria-busy={chapterLoading || tocLoading}
              animate={{ rotateY: closing && !reducedMotion ? 7 : 0, scaleX: closing && !reducedMotion ? 0.96 : 1 }}
              transition={{ duration: reducedMotion ? 0 : 0.22 }}>
              <div className="reader-paper">
                <ReaderRibbon marked={journal.bookmarks.some(item => item.pageNumber === firstPage)} onToggle={() => {
                  if (!visibleChapter || chapterLoading) return;
                  const bounds = pagination.viewport.current?.getBoundingClientRect();
                  const paragraph = Array.from(pagination.text.current?.querySelectorAll<HTMLElement>('p[id]') ?? [])
                    .find(item => Array.from(item.getClientRects()).some(rect => bounds && rect.left >= bounds.left - 1 && rect.left < bounds.right && rect.bottom > bounds.top));
                  journal.toggleBookmark(firstPage, paragraph?.id.replace(/^paragraph-/, ''));
                }} />
                <div className="reader-running-head" aria-hidden="true"><span>{metadata?.authors.join(', ') || 'SMARTLIBAI'}</span><span>{selected?.title || title}</span></div>
                <div ref={pagination.viewport} className="reader-page-viewport reader-body" data-testid="reader-body">
                  {tocLoading && <p className="reader-loading" role="status">Đang tải mục lục…</p>}
                  {tocError && <div role="alert" className="reader-local-error"><p>{tocError}</p>
                    <button type="button" className="reader-tool" onClick={() => setTocAttempt(value => value + 1)}>Thử lại mục lục</button></div>}
                  {!tocLoading && !tocError && chapters.length === 0 && <p role="status">Sách chưa có chương để đọc.</p>}
                  {chapterLoading && <p className="reader-loading" role="status">Đang tải nội dung chương…</p>}
                  {chapterError && <div className="reader-local-error" role="alert"><p>{chapterError}</p>
                    <button type="button" className="reader-tool" onClick={() => setChapterAttempt(value => value + 1)}>Thử lại chương</button>
                    <button type="button" className="reader-tool" onClick={() => setClosing(true)}>Về chi tiết</button></div>}
                  {!chapterError && !chapterLoading && visibleChapter && <article ref={pagination.text} className="reader-book-text" aria-label="Nội dung chương"
                    data-chapter-id={visibleChapter.chapter_id}
                    style={{ visibility: restoringPosition ? 'hidden' : undefined,
                      transform: pagination.desktop ? `translateX(-${pagination.spread * pagination.step}px)` : undefined }}>
                    <p className="reader-chapter-eyebrow">Mục {position + 1}/{chapters.length}</p>
                    <h1 id="reader-heading">{selected?.title || 'Đọc sách'}</h1>
                    {visibleChapter.paragraphs.map(paragraph => <AnnotatedParagraph key={paragraph.paragraph_id}
                      paragraph={paragraph} annotations={journal.annotations}
                      footnoteSourceUrl={bookId === 'B_ece10aa1-7984-446c-90c8-b2f1d81704e3' && selected?.title
                        ? (() => {
                            const revisions: Record<string, number> = { 'Lời tựa': 13335, 'Chương I': 13340,
                              'Chương II': 13350, 'Chương III': 13356, 'Chương IV': 13357 };
                            const revision = revisions[selected.title];
                            const page = `Thầy_Chung_trúng_số/${selected.title.replace(/ /g, '_')}`;
                            return revision ? `https://vi.wikisource.org/w/index.php?title=${encodeURIComponent(page)}&oldid=${revision}` : undefined;
                          })()
                        : undefined}
                      citation={citation && paragraph.order_no >= citation.paragraph_start && paragraph.order_no <= citation.paragraph_end
                        ? citation : undefined} />)}
                  </article>}
                  {!chapterError && !chapterLoading && !visibleChapter && !tocLoading && !tocError && chapters.length > 0 &&
                    <p className="reader-empty">Chọn một chương trong mục lục để bắt đầu đọc.</p>}
                </div>
                <div className="reader-page-numbers" aria-hidden="true"><span>{firstPage}</span><span>{firstPage < pagination.pages ? firstPage + 1 : ''}</span></div>
                <div className="reader-book-gutter" aria-hidden="true" />
              </div>
            </motion.section>
            <button type="button" className="reader-page-arrow reader-page-arrow-next" aria-label="Trang sau" disabled={nextDisabled}
              onClick={() => turnPage(1)}><ChevronRight size={24} aria-hidden="true" /></button>
          </motion.div>
          {!mobile && chapterNavigation}
          {chunkId && qa.state.phase === 'result' && <button type="button" className="reader-tool reader-qa-return"
            onClick={() => setAssistantOpen(true)}>Quay lại câu trả lời</button>}
          <span className="sr-only" aria-live="polite">
            {journal.notice || (visibleChapter && !chapterLoading ? `Đã tải ${visibleChapter.title}` : '')}
          </span>
        </div>
        <AnimatePresence initial={false}>
          {assistantOpen && <>
            <motion.aside ref={assistantPanel} id="reader-assistant" className="reader-assistant" aria-labelledby="reader-assistant-title"
              initial={{ x: reducedMotion ? 0 : 32, opacity: 0 }} animate={{ x: 0, opacity: 1 }}
              exit={{ x: reducedMotion ? 0 : 16, opacity: 0 }} transition={{ duration: reducedMotion ? 0 : 0.24, ease: [0.22, 1, 0.36, 1] }}>
              <ReaderAssistantPanel qa={qa} turns={conversation} bookTitle={title} chapterTitle={selected?.title ?? ''} chapters={chapters}
                availability={fixture ? 'fixture' : qaAvailability}
                onRefresh={() => setQACheck(value => value + 1)} onCitation={openCitation} onClose={closeAssistant} />
            </motion.aside>
          </>}
        </AnimatePresence>
      </div>
      <ReaderAnnotationToolbar chapter={visibleChapter} article={pagination.text} viewport={pagination.viewport}
        journal={journal} context={`${pagination.spread}:${fontSize}:${tone}:${assistantOpen}`} tone={tone} />
      {mobile && typeof document !== 'undefined' && createPortal(<div className="reader-studio reader-mobile-controls" data-tone={tone}>
        {tocToggle}{chapterNavigation}{aiToggle}{toc}
      </div>, document.body)}
    </motion.div>
  );
}
