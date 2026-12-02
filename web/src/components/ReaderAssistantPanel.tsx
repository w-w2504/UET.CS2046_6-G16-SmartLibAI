import { BookOpen, Send, Sparkles, X } from 'lucide-react';

/** UI boundary for the separately developed RAG integration. */
export function ReaderAssistantPanel({ chapterTitle, onClose }: { chapterTitle?: string; onClose: () => void }) {
  return <>
    <div className="reader-assistant-heading">
      <h2 id="reader-assistant-title"><Sparkles size={21} aria-hidden="true" /> Trợ lý đọc sách AI</h2>
      <button type="button" className="reader-tool" onClick={onClose} aria-label="Đóng trợ lý AI"><X size={19} /></button>
    </div>
    <section className="reader-assistant-summary" aria-labelledby="reader-summary-title">
      <span className="reader-assistant-eyebrow"><BookOpen size={14} aria-hidden="true" /> Chương đang đọc</span>
      <h3 id="reader-summary-title">Tóm tắt chương</h3>
      {chapterTitle && <p className="reader-assistant-chapter">{chapterTitle}</p>}
      <p>Tóm tắt sẽ xuất hiện tại đây khi trợ lý AI sẵn sàng.</p>
    </section>
    <section className="reader-assistant-questions" aria-labelledby="reader-questions-title">
      <h3 id="reader-questions-title">Gợi ý câu hỏi</h3>
      <div className="reader-question-chips">
        {['Nội dung chính là gì?', 'Giải thích đoạn đang đọc', 'Những ý nào đáng ghi nhớ?'].map(question =>
          <button type="button" key={question} disabled title="Trợ lý AI chưa khả dụng">{question}</button>)}
      </div>
    </section>
    <div className="reader-assistant-empty" role="status">
      <span className="reader-assistant-symbol"><Sparkles size={20} aria-hidden="true" /></span>
      <p>Hỏi đáp chưa được triển khai trong bản đọc cơ bản. Bạn có thể tiếp tục đọc và chuyển chương.</p>
    </div>
    <div className="reader-assistant-compose" aria-describedby="reader-ai-availability">
      <label className="sr-only" htmlFor="reader-ai-question">Hỏi AI về nội dung đang đọc</label>
      <textarea id="reader-ai-question" rows={2} disabled placeholder="Hỏi AI về nội dung đang đọc…" />
      <button type="button" disabled aria-label="Gửi câu hỏi" title="Trợ lý AI chưa khả dụng"><Send size={18} aria-hidden="true" /></button>
    </div>
    <p id="reader-ai-availability" className="reader-assistant-footnote">Tóm tắt và hỏi đáp hiện chưa khả dụng.</p>
  </>;
}
