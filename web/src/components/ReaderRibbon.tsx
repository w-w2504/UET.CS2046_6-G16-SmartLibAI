import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { Bookmark } from 'lucide-react';

export function ReaderRibbon({ marked, onToggle }: { marked: boolean; onToggle: () => void }) {
  const reduced = useReducedMotion();
  return <button type="button" className={`reader-bookmark-toggle${marked ? ' is-marked' : ''}`}
    aria-label={marked ? 'Bỏ đánh dấu trang' : 'Đánh dấu trang'} aria-pressed={marked} onClick={onToggle}>
    <AnimatePresence initial={false}>
      {marked ? <motion.span key="ribbon" className="reader-ribbon" aria-hidden="true"
        initial={{ scaleY: reduced ? 1 : 0.75, opacity: 0 }} animate={{ scaleY: 1, opacity: 1 }}
        exit={{ scaleY: reduced ? 1 : 0.9, opacity: 0 }} transition={{ duration: reduced ? 0 : 0.24, ease: [0.22, 1, 0.36, 1] }} />
        : <span key="hint" className="reader-bookmark-hint"><Bookmark size={19} aria-hidden="true" /></span>}
    </AnimatePresence>
  </button>;
}
