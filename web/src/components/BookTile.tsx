import type { BookSummary } from '../types/api';
import { withSnapshot } from '../services/navigation';
import { BookCover } from './BookCover';

export function BookTile({
  book,
  onNavigate,
  onSelectBook,
  snapshotId,
  isDimmed = false,
}: {
  book: Pick<BookSummary, 'book_id' | 'cover_url' | 'title'> & { authors?: string[] };
  onNavigate: (path: string) => void;
  onSelectBook?: () => void;
  snapshotId?: string | null;
  isDimmed?: boolean;
}) {
  const path = `/books/${encodeURIComponent(book.book_id)}`;

  return (
    <article className={isDimmed ? 'book-tile is-dimmed' : 'book-tile'}>
      <a
        href={withSnapshot(path, snapshotId)}
        onClick={(event) => {
          if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) {
            return;
          }
          event.preventDefault();
          onSelectBook?.();
          onNavigate(withSnapshot(path, snapshotId));
        }}
      >
        <div className="book-tile-cover-frame">
          <BookCover
            bookId={book.book_id}
            coverUrl={book.cover_url}
            title={book.title}
            variant="flat"
            decorative
          />
        </div>
        <h3 className="book-tile-title">{book.title}</h3>
      </a>
      {book.authors && book.authors.length > 0 && (
        <p className="book-tile-author">{book.authors.join(', ')}</p>
      )}
    </article>
  );
}
