import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { ArrowRight, ArrowUp, ArrowUpRight, ChevronDown, Sparkles, X } from 'lucide-react';
import type { ChapterSummary, Citation, QAResponse } from '../types/api';
import { QUESTION_LIMIT, type useReaderQA } from '../services/useReaderQA';
import '../styles/reader-assistant.css';

type ReaderQA = ReturnType<typeof useReaderQA>;
interface ConversationTurn {
  id: number;
  question: string;
  phase: 'loading' | 'error' | 'result';
  result?: QAResponse;
  error?: string;
}

/** Presentation history lives with the Reader session; the RAG hook and payload stay unchanged. */
export function useReaderConversation(qa: ReaderQA) {
  const [turns, setTurns] = useState<ConversationTurn[]>([]);
  const observed = useRef<ReaderQA['state']>();
  const sequence = useRef(0);
  useEffect(() => {
    if (observed.current === qa.state) return;
    observed.current = qa.state;
    const state = qa.state;
    if (state.phase === 'loading') {
      const question = qa.question.normalize('NFC').trim();
      const id = ++sequence.current;
      setTurns(previous => {
        const last = previous[previous.length - 1];
        return last?.phase === 'error' && last.question === question
          ? [...previous.slice(0, -1), { id: last.id, question, phase: 'loading' }]
          : [...previous, { id, question, phase: 'loading' }];
      });
      qa.setQuestion('');
    } else if (state.phase === 'result' || state.phase === 'error') {
      setTurns(previous => previous.map((turn, index) => index !== previous.length - 1 || turn.phase !== 'loading' ? turn
        : state.phase === 'result' ? { ...turn, phase: 'result', result: state.data }
          : { ...turn, phase: 'error', error: state.message }));
    }
  }, [qa.state, qa.question]);
  return turns;
}

type AnswerCitation = QAResponse['citations'][number];
type MetadataCitation = Extract<AnswerCitation, { source_type: 'book_metadata' }>;
function isMetadata(source: AnswerCitation): source is MetadataCitation {
  return 'source_type' in source && source.source_type === 'book_metadata';
}
function metadataPath(source: MetadataCitation) {
  return `/books/${encodeURIComponent(source.book_id)}?snapshot_id=${encodeURIComponent(source.snapshot_id)}#book-${encodeURIComponent(source.field)}`;
}

function CitationAction({ source, number, children, onCitation, className }: {
  source: AnswerCitation; number: number; children: ReactNode; onCitation: (source: Citation) => void; className: string;
}) {
  return isMetadata(source)
    ? <a className={className} href={metadataPath(source)} target="_blank" rel="noopener noreferrer" aria-label={`Mở trích dẫn ${number}`}>{children}</a>
    : <button type="button" className={className} onClick={() => onCitation(source)} aria-label={`Mở trích dẫn ${number}`}>{children}</button>;
}

function Answer({ result, onCitation }: { result: QAResponse; onCitation: (source: Citation) => void }) {
  return <div className="reader-chat-answer">{result.answer.split(/\n\s*\n/).map((paragraph, paragraphIndex) => <p key={paragraphIndex}>
    {paragraph.split(/(\[C\d+\])/gi).map((part, index) => {
      const match = /^\[C\d+\]$/i.test(part) ? result.citations.findIndex(source => source.label.replace(/[\[\]]/g, '').toUpperCase() === part.slice(1, -1).toUpperCase()) : -1;
      return match < 0 ? part : <CitationAction key={index} className="reader-chat-citation-badge" number={match + 1}
        source={result.citations[match]} onCitation={onCitation}>{match + 1}</CitationAction>;
    })}
  </p>)}</div>;
}

function CitationCard({ sources, chapters, onCitation }: { sources: AnswerCitation[]; chapters: ChapterSummary[]; onCitation: (source: Citation) => void }) {
  const [expandedQuotes, setExpandedQuotes] = useState<string[]>([]);
  return <details className="reader-chat-citations" open>
    <summary>Trích dẫn từ sách ({sources.length}) <ChevronDown size={14} aria-hidden="true" /></summary>
    <ol>{sources.map((source, index) => {
      const key = `${source.label}:${index}`;
      const expanded = expandedQuotes.includes(key);
      const chapter = !isMetadata(source) ? chapters.find(chapter => chapter.chapter_id === source.chapter_id) : undefined;
      const location = isMetadata(source) ? (source.field === 'authors' ? 'Thông tin tác giả' : 'Giới thiệu sách')
        : `${chapter ? `Chương ${chapter.order_no}` : 'Vị trí trong sách'} · Đoạn ${source.paragraph_start}`;
      return <li key={key}>
        <button type="button" className={`reader-chat-quote${expanded ? ' is-expanded' : ''}`} aria-expanded={expanded}
          aria-label={`${expanded ? 'Thu gọn' : 'Mở rộng'} đoạn trích ${index + 1}`}
          onClick={() => setExpandedQuotes(previous => expanded ? previous.filter(item => item !== key) : [...previous, key])}>
          <span>“{source.quote}”</span>
        </button>
        <CitationAction className="reader-chat-location" source={source} number={index + 1} onCitation={onCitation}>
          <span>{location}</span><ArrowUpRight size={12} aria-hidden="true" />
        </CitationAction>
      </li>;
    })}</ol>
  </details>;
}

export function ReaderAssistantPanel({ qa, turns, bookTitle, chapterTitle, chapterNumber, chapters, availability, onRefresh, onCitation, onClose }: {
  qa: ReaderQA;
  turns: ConversationTurn[];
  bookTitle: string;
  chapterTitle: string;
  chapterNumber?: number;
  chapters: ChapterSummary[];
  availability: 'checking' | 'available' | 'unavailable' | 'error' | 'fixture';
  onRefresh: () => void;
  onCitation: (citation: Citation) => void;
  onClose: () => void;
}) {
  const asking = qa.state.phase === 'loading';
  const messages = useRef<HTMLDivElement>(null);
  const textarea = useRef<HTMLTextAreaElement>(null);
  const stickToBottom = useRef(true);
  const [queuedPrompt, setQueuedPrompt] = useState<string | null>(null);

  useLayoutEffect(() => {
    const input = textarea.current;
    if (!input) return;
    input.style.height = 'auto';
    input.style.height = `${Math.max(44, Math.min(input.scrollHeight, 140))}px`;
  }, [qa.question, availability]);
  useLayoutEffect(() => {
    const list = messages.current;
    if (list && stickToBottom.current) list.scrollTop = list.scrollHeight;
  }, [turns, availability]);
  useEffect(() => {
    if (queuedPrompt === null || availability !== 'available' || asking || !qa.canSubmit || qa.question !== queuedPrompt) return;
    setQueuedPrompt(null);
    void qa.submit();
  }, [queuedPrompt, qa, availability, asking]);

  function send() {
    if (!qa.canSubmit || availability !== 'available') return;
    stickToBottom.current = true;
    setQueuedPrompt(null);
    void qa.submit();
  }
  function prompt(question: string) {
    if (asking || availability !== 'available') return;
    stickToBottom.current = true;
    qa.setQuestion(question); setQueuedPrompt(question);
  }

  return <>
    <div className="reader-chat-header">
      <div className="reader-assistant-heading">
        <h2 id="reader-assistant-title"><Sparkles size={20} aria-hidden="true" /> Libby</h2>
        <button type="button" className="reader-tool" onClick={onClose} aria-label="Đóng Libby"><X size={19} aria-hidden="true" /></button>
      </div>
      <p className="reader-chat-context" title={`Đang đọc cùng bạn: ${bookTitle}${chapterNumber ? ` · Chương ${chapterNumber}` : ''}`}>
        <span>Đang đọc cùng bạn: {bookTitle}</span>{chapterNumber && <span>· Chương {chapterNumber}</span>}
      </p>
    </div>

    <div ref={messages} className="reader-chat-messages" role="log" aria-label="Hội thoại đọc sách" aria-live="polite" aria-relevant="additions text"
      onScroll={event => { const list = event.currentTarget; stickToBottom.current = list.scrollHeight - list.scrollTop - list.clientHeight < 48; }}>
      {availability !== 'available' && <div className="reader-chat-feedback" role="status">
        {availability === 'checking' && <p>Đang kiểm tra khả năng hỏi đáp…</p>}
        {availability === 'fixture' && <p>Bản đọc mẫu chưa có dữ liệu hỏi đáp.</p>}
        {availability === 'unavailable' && <p>Hỏi đáp chưa sẵn sàng cho sách trong phiên bản này. Bạn vẫn có thể đọc sách.</p>}
        {availability === 'error' && <p>Chưa kiểm tra được khả năng hỏi đáp. Bạn vẫn có thể đọc sách.</p>}
        {(availability === 'unavailable' || availability === 'error') && <button type="button" className="reader-tool" onClick={onRefresh}>Kiểm tra lại</button>}
      </div>}
      {turns.map(turn => <div className="reader-chat-turn" key={turn.id}>
        <div className="reader-chat-question"><span className="sr-only">Bạn: </span>{turn.question}</div>
        <div className="reader-chat-response"><p className="reader-chat-speaker">Libby</p>
          {turn.phase === 'loading' && <p className="reader-chat-pending" role="status">Đang tìm dẫn chứng và trả lời…</p>}
          {turn.phase === 'error' && <div className="reader-chat-feedback" role="alert"><p>{turn.error}</p>
            <button type="button" className="reader-tool" disabled={asking || availability !== 'available'} onClick={() => prompt(turn.question)}>Thử lại</button></div>}
          {turn.result && (turn.result.status === 'answered' ? <>
            <Answer result={turn.result} onCitation={onCitation} />
            {turn.result.citations.length > 0 && <CitationCard sources={turn.result.citations} chapters={chapters} onCitation={onCitation} />}
          </> : <p className="reader-chat-status">{turn.result.message || 'Chưa đủ dẫn chứng trong sách để trả lời câu hỏi này.'}</p>)}
        </div>
      </div>)}
    </div>

    <div className="reader-chat-composer">
      <div className={`reader-chat-prompts${!turns.length ? ' is-stacked' : ''}`} aria-label="Câu hỏi gợi ý">
        {[
          { label: 'Tóm tắt diễn biến chương này', question: `Tóm tắt diễn biến chương đang đọc${chapterTitle ? `: ${chapterTitle}` : ''}.` },
          { label: 'Giải nghĩa từ ngữ cổ trong đoạn này', question: `Giải nghĩa các từ ngữ cổ trong chương đang đọc${chapterTitle ? `: ${chapterTitle}` : ''}.` },
          { label: 'Bối cảnh câu chuyện ở đâu?', question: `Bối cảnh câu chuyện trong chương đang đọc${chapterTitle ? `: ${chapterTitle}` : ''} ở đâu?` },
        ].map(item => <button type="button" key={item.label} disabled={asking || availability !== 'available'} onClick={() => prompt(item.question)}><span>{item.label}</span><ArrowRight size={14} aria-hidden="true" /></button>)}
      </div>
      <form onSubmit={event => { event.preventDefault(); send(); }}>
        <label htmlFor="reader-qa-question" className="sr-only">Hỏi Libby về cuốn sách này</label>
        <div className="reader-chat-input-wrap">
          <textarea id="reader-qa-question" ref={textarea} rows={1} value={qa.question} readOnly={asking} disabled={availability !== 'available'}
            placeholder="Hỏi Libby về cuốn sách này..." aria-invalid={qa.tooLong} aria-describedby={qa.tooLong ? 'reader-qa-limit' : undefined}
            onChange={event => { setQueuedPrompt(null); qa.setQuestion(event.target.value); }}
            onKeyDown={event => {
              if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); send(); }
            }} />
          <button className="reader-chat-send" type="submit" disabled={!qa.canSubmit || availability !== 'available'} aria-label="Gửi câu hỏi"><ArrowUp size={19} aria-hidden="true" /></button>
        </div>
        {qa.tooLong && <p id="reader-qa-limit" className="reader-chat-limit" role="alert">Câu hỏi tối đa {QUESTION_LIMIT} ký tự.</p>}
      </form>
    </div>
  </>;
}
