import { useEffect, useRef, useState, type CSSProperties, type RefObject, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { Pencil, Trash2, X } from 'lucide-react';
import type { ChapterDetail, Paragraph } from '../types/api';
import { HIGHLIGHT_COLORS, overlaps, type HighlightColor, type ReaderAnnotation, type TextSegment, useReaderJournal } from '../services/readerJournal';

export function AnnotatedParagraph({ paragraph, annotations, citation, footnoteSourceUrl }: {
  paragraph: Paragraph;
  annotations: ReaderAnnotation[];
  citation?: { char_start: number; char_end: number };
  footnoteSourceUrl?: string;
}) {
  const parts: ReactNode[] = [];
  const points = citation ? Array.from(paragraph.text) : [];
  const citationStart = citation ? points.slice(0, Math.max(0, citation.char_start - paragraph.char_start)).join('').length : 0;
  const citationEnd = citation ? points.slice(0, Math.max(0, citation.char_end - paragraph.char_start)).join('').length : 0;
  function visibleText(value: string) {
    if (!footnoteSourceUrl) return value;
    return value.split(/(\[\d+\])/g).map((part, index) => /^\[\d+\]$/.test(part)
      ? <sup className="reader-footnote-ref" key={index}><a href={`${footnoteSourceUrl}#cite_note-${part.slice(1, -1)}`}
          target="_blank" rel="noreferrer" title="Đọc chú thích tại bản Wikisource">{part}</a></sup>
      : part);
  }
  function passage(start: number, end: number) {
    const from = Math.max(start, citationStart);
    const to = Math.min(end, citationEnd);
    if (from >= to) return visibleText(paragraph.text.slice(start, end));
    return <span key={start}>
      {visibleText(paragraph.text.slice(start, from))}
      <span className="reader-citation-highlight">{visibleText(paragraph.text.slice(from, to))}</span>
      {visibleText(paragraph.text.slice(to, end))}
    </span>;
  }
  const segments = annotations.flatMap(annotation => annotation.segments.filter(segment => segment.paragraphId === paragraph.paragraph_id
    && paragraph.text.slice(segment.start, segment.end) === segment.quote).map(segment => ({ ...segment, annotation })))
    .sort((a, b) => a.start - b.start);
  let cursor = 0;
  for (const segment of segments) {
    if (segment.start < cursor) continue;
    parts.push(passage(cursor, segment.start));
    parts.push(<mark key={`${segment.annotation.id}:${segment.start}`} data-annotation-id={segment.annotation.id}
      className={segment.annotation.note ? 'reader-highlight has-note' : 'reader-highlight'}
      style={{ '--highlight-color': HIGHLIGHT_COLORS[segment.annotation.color] } as CSSProperties}
      tabIndex={0} role="button" aria-label={segment.annotation.note ? `Ghi chú: ${segment.annotation.note}` : 'Sửa đoạn đã bôi màu'}>{passage(segment.start, segment.end)}</mark>);
    cursor = segment.end;
  }
  parts.push(passage(cursor, paragraph.text.length));
  return <p id={`paragraph-${paragraph.paragraph_id}`} data-paragraph-id={paragraph.paragraph_id}>{parts}</p>;
}

type ActiveSelection = { segments: TextSegment[]; id?: string; x: number; y: number; below: boolean; color: HighlightColor; note: string };

export function ReaderAnnotationToolbar({ chapter, article, viewport, journal, context, tone }: {
  chapter: ChapterDetail | null; article: RefObject<HTMLElement>; viewport: RefObject<HTMLDivElement>;
  journal: ReturnType<typeof useReaderJournal>; context: string; tone: string;
}) {
  const [active, setActive] = useState<ActiveSelection | null>(null);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState('');
  const [status, setStatus] = useState('');
  const panel = useRef<HTMLDivElement>(null);
  const noteInput = useRef<HTMLTextAreaElement>(null);
  const latest = useRef(journal);
  latest.current = journal;
  const close = () => { setActive(null); setEditing(false); };
  useEffect(close, [context, chapter?.chapter_id]);
  useEffect(() => { if (editing) noteInput.current?.focus(); }, [editing]);

  useEffect(() => {
    if (!chapter) return;
    const place = (rect: DOMRect, segments: TextSegment[], annotation?: ReaderAnnotation) => {
      const header = document.querySelector('.reader-topbar')?.getBoundingClientRect().bottom ?? 0;
      const below = rect.top - 60 < header;
      const existing = annotation ?? latest.current.annotations.find(item => overlaps(item.segments, segments));
      setActive({ segments: annotation?.segments ?? segments, id: existing?.id,
        x: Math.min(window.innerWidth - 174, Math.max(174, rect.left + rect.width / 2)),
        y: below ? Math.min(window.innerHeight - 160, rect.bottom + 10) : rect.top - 10,
        below, color: existing?.color ?? 'yellow', note: existing?.note ?? '' });
      setDraft(existing?.note ?? ''); setEditing(false);
    };
    const selectText = () => {
      const root = article.current;
      const selection = window.getSelection();
      if (!root || !selection || selection.isCollapsed || !selection.rangeCount) return;
      const range = selection.getRangeAt(0);
      if (!root.contains(range.startContainer) || !root.contains(range.endContainer) || !selection.toString().trim()) return;
      const segments: TextSegment[] = [];
      for (const paragraph of chapter.paragraphs) {
        const element = document.getElementById(`paragraph-${paragraph.paragraph_id}`);
        if (!element || !range.intersectsNode(element)) continue;
        const before = document.createRange(); before.selectNodeContents(element);
        let start = 0, end = paragraph.text.length;
        if (element.contains(range.startContainer)) { before.setEnd(range.startContainer, range.startOffset); start = before.toString().length; }
        if (element.contains(range.endContainer)) { before.selectNodeContents(element); before.setEnd(range.endContainer, range.endOffset); end = before.toString().length; }
        if (end > start) segments.push({ paragraphId: paragraph.paragraph_id, start, end, quote: paragraph.text.slice(start, end) });
      }
      if (!segments.length) return;
      const bounds = viewport.current?.getBoundingClientRect();
      const rect = Array.from(range.getClientRects()).find(r => r.width > 0 && r.height > 0 && r.top < window.innerHeight
        && r.bottom > 0 && (!bounds || r.right > bounds.left && r.left < bounds.right));
      if (rect) place(rect, segments);
    };
    const clickMark = (event: MouseEvent | KeyboardEvent) => {
      if (event instanceof KeyboardEvent && event.key !== 'Enter' && event.key !== ' ') return;
      const target = (event.target as HTMLElement)?.closest<HTMLElement>('[data-annotation-id]');
      if (!target || !article.current?.contains(target) || !window.getSelection()?.isCollapsed) return;
      const annotation = latest.current.annotations.find(item => item.id === target.dataset.annotationId);
      if (annotation) { event.preventDefault(); place(target.getBoundingClientRect(), annotation.segments, annotation); }
    };
    const pointer = (event: PointerEvent) => {
      if (!panel.current?.contains(event.target as Node)) close();
    };
    const key = (event: KeyboardEvent) => {
      if (event.key === 'Escape') { close(); article.current?.querySelector<HTMLElement>('[data-annotation-id]')?.focus({ preventScroll: true }); }
      if (!panel.current?.contains(event.target as Node)) {
        clickMark(event);
        if (event.key.startsWith('Arrow') && event.shiftKey) requestAnimationFrame(selectText);
      }
    };
    const mouseup = (event: MouseEvent) => { if (!panel.current?.contains(event.target as Node)) selectText(); };
    const selectionChanged = () => { if (!panel.current?.contains(document.activeElement)) selectText(); };
    const outsideScroll = (event: Event) => { if (!panel.current?.contains(event.target as Node)) close(); };
    document.addEventListener('pointerdown', pointer);
    document.addEventListener('mouseup', mouseup); document.addEventListener('selectionchange', selectionChanged);
    document.addEventListener('click', clickMark); document.addEventListener('keydown', key);
    window.addEventListener('resize', close); window.addEventListener('scroll', outsideScroll, true);
    return () => {
      document.removeEventListener('pointerdown', pointer); document.removeEventListener('mouseup', mouseup);
      document.removeEventListener('selectionchange', selectionChanged); document.removeEventListener('click', clickMark);
      document.removeEventListener('keydown', key); window.removeEventListener('resize', close); window.removeEventListener('scroll', outsideScroll, true);
    };
  }, [chapter, article, viewport]);

  const save = (color: HighlightColor, note: string) => {
    if (!active) return;
    const id = journal.saveAnnotation(active.segments, color, note, active.id);
    window.getSelection()?.removeAllRanges();
    setActive({ ...active, id, color, note }); setStatus(note ? 'Đã lưu ghi chú.' : 'Đã bôi màu đoạn văn.');
  };
  const panelHeight = editing ? 270 : 52;
  const headerBottom = typeof document !== 'undefined' ? document.querySelector('.reader-topbar')?.getBoundingClientRect().bottom ?? 0 : 0;
  const panelTop = active ? Math.max(8, Math.min(Math.max(headerBottom + 8, active.below ? active.y : active.y - panelHeight),
    window.innerHeight - panelHeight - (window.innerWidth < 900 ? 96 : 12))) : 0;
  return <>
    <span className="sr-only" role="status">{status || journal.notice}</span>
    {active && createPortal(<div ref={panel} className={`reader-selection-popover${active.below ? ' is-below' : ''}`} data-tone={tone}
      style={{ left: active.x, top: panelTop, transform: 'translateX(-50%)' }} onPointerDown={event => {
        if ((event.target as HTMLElement).tagName !== 'TEXTAREA') event.preventDefault();
        event.stopPropagation();
      }}>
      <div role="toolbar" aria-label="Bôi màu và ghi chú" className="reader-selection-tools">
        {(Object.keys(HIGHLIGHT_COLORS) as HighlightColor[]).map(color => <button key={color} type="button"
          className="reader-highlight-swatch" aria-pressed={active.id ? active.color === color : false}
          aria-label={{ yellow: 'Bôi màu vàng kem', green: 'Bôi màu xanh lá', pink: 'Bôi màu hồng đất', blue: 'Bôi màu xanh dương' }[color]}
          onClick={() => save(color, active.note)}><span style={{ backgroundColor: HIGHLIGHT_COLORS[color] }} /></button>)}
        <span className="reader-selection-divider" />
        <button type="button" className="reader-note-trigger" onClick={() => { setDraft(active.note); setEditing(value => !value); }}><Pencil size={15} aria-hidden="true" /> Ghi chú</button>
        <button type="button" className="reader-selection-delete" aria-label="Xóa highlight và ghi chú" onClick={() => {
          journal.deleteAnnotation(active.segments, active.id); window.getSelection()?.removeAllRanges(); close(); setStatus('Đã xóa đánh dấu và ghi chú.');
        }}><Trash2 size={16} /></button>
      </div>
      {editing && <form className="reader-note-editor" onSubmit={event => { event.preventDefault(); save(active.color, draft.trim()); setEditing(false); }}>
        <div><label htmlFor="reader-note-input">Ghi chú của bạn</label><button type="button" aria-label="Đóng ô ghi chú" onClick={() => setEditing(false)}><X size={15} /></button></div>
        <textarea ref={noteInput} id="reader-note-input" maxLength={1000} value={draft} onChange={event => setDraft(event.target.value)} placeholder="Viết suy nghĩ của bạn về đoạn này…" />
        <footer><span>{draft.length}/1000</span><button type="submit">Lưu ghi chú</button></footer>
      </form>}
    </div>, document.body)}
  </>;
}
