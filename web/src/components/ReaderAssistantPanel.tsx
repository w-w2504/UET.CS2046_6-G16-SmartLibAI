import { BookOpen, Sparkles, X } from 'lucide-react';

/** UI boundary for the separately developed RAG integration. */
export function ReaderAssistantPanel({ onClose }: { onClose: () => void }) {
  return <>
    <div className="reader-assistant-heading">
      <h2 id="reader-assistant-title"><Sparkles size={21} aria-hidden="true" /> Trợ lý đọc sách AI</h2>
      <button type="button" className="reader-tool" onClick={onClose} aria-label="Đóng trợ lý AI"><X size={19} /></button>
    </div>
    <div className="reader-assistant-empty">
      <span className="reader-assistant-symbol"><BookOpen size={25} aria-hidden="true" /></span>
      <h3>Cùng bạn hiểu từng trang sách</h3>
      <p>Hỏi đáp chưa được triển khai trong bản đọc cơ bản. Bạn có thể tiếp tục đọc và chuyển chương.</p>
    </div>
    <p className="reader-assistant-footnote">Không gian dành cho những điều bạn muốn tìm hiểu khi đọc.</p>
  </>;
}
