import type { MouseEvent } from 'react';
import { Bookmark, BookmarkCheck } from 'lucide-react';
import { BookCover } from './BookCover';
import { withSnapshot } from '../services/navigation';
import { genreLabel } from '../services/taxonomy';
import type { ExploreBook } from '../services/exploreCatalog';
import type { ReadingPosition } from '../services/readingPosition';

export function ExploreBookCard({ book, snapshotId, saved, progress, onSave, onOpen, genreNames }: {
  book: ExploreBook; snapshotId: string; saved: boolean; progress?: ReadingPosition;
  onSave: () => void; onOpen: (path: string, book: ExploreBook) => void; genreNames?: ReadonlyMap<string, string>;
}) {
  const path = withSnapshot(`/books/${encodeURIComponent(book.book_id)}`, snapshotId);
  const open = (event: MouseEvent<HTMLAnchorElement>) => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
    event.preventDefault(); onOpen(path, book);
  };
  return <article className="explore-book-card">
    <div className="explore-cover-stage">
      <a href={path} onClick={open} className="explore-cover-link" aria-label={`Xem sách: ${book.title}`}>
        <BookCover bookId={book.book_id} coverUrl={book.cover_url} title={book.title} decorative />
      </a>
      <button type="button" className={`explore-save${saved ? ' is-saved' : ''}`} aria-pressed={saved}
        aria-label={`${saved ? 'Bỏ lưu' : 'Lưu sách'}: ${book.title}`} onClick={onSave}>
        {saved ? <BookmarkCheck size={19} aria-hidden="true" /> : <Bookmark size={19} aria-hidden="true" />}
      </button>
    </div>
    <div className="explore-book-copy">
      <h3><a href={path} onClick={open}>{book.title}</a></h3>
      <p className="explore-book-author" title={book.authors.join(', ')}>{book.authors.join(', ') || 'Chưa có tác giả'}</p>
      <div className="explore-book-meta">{progress ? <>
        <span>Đang đọc · Chương {progress.chapterNumber}/{progress.chapterCount}</span>
        <progress max={100} value={(progress.chapterNumber - 1 + progress.pageNumber / progress.pageCount) / progress.chapterCount * 100} aria-label={`Tiến độ ${book.title}`} />
      </> : <span>{book.genres.map(code => genreNames?.get(code) ?? genreLabel(code)).slice(0, 2).join(' · ') || 'Sách tiếng Việt'}</span>}</div>
      <p className="explore-book-summary">{book.summary}</p>
    </div>
  </article>;
}
