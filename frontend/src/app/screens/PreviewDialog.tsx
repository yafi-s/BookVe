import { useId } from 'react';
import type { Book } from '../client/types';
import { AddButtons } from '../ui/AddButtons';
import { BookFacts } from '../ui/BookFacts';
import { Cover, Glow } from '../ui/Cover';
import { Dialog } from '../ui/Dialog';

/** A book that is not on the shelf yet. */
export function PreviewDialog({ book, onClose }: { book: Book; onClose: () => void }) {
  const id = useId();
  return (
    <Dialog labelledBy={id} onClose={onClose}>
      <div className="detail">
        <div className="detail-art">
          <Glow book={book} />
          <Cover book={book} eager />
        </div>
        <div className="detail-main">
          <h2 id={id} tabIndex={-1}>{book.title}</h2>
          <p className="detail-author">{book.author}</p>
          <BookFacts book={book} />
          <p className="description">{book.description ?? 'No description is available for this book.'}</p>
          <AddButtons book={book} onAdded={onClose} />
        </div>
      </div>
    </Dialog>
  );
}
