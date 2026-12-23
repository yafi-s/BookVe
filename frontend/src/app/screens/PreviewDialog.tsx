import { useId, type CSSProperties } from 'react';
import type { Book } from '../client/types';
import { clothVars } from '../lib/cloth';
import { useMediaQuery } from '../lib/hooks';
import { AddButtons } from '../ui/AddButtons';
import { BookFacts } from '../ui/BookFacts';
import { Cover } from '../ui/Cover';
import { Dialog } from '../ui/Dialog';
import { Spine } from '../ui/Spine';

/** A book that is not on the shelf yet. */
export function PreviewDialog({ book, onClose }: { book: Book; onClose: () => void }) {
  const id = useId();
  const roomy = useMediaQuery('(min-width: 721px)');
  return (
    <Dialog labelledBy={id} onClose={onClose}>
      <div className="detail" style={clothVars(book) as CSSProperties}>
        <div className="detail-art"><div className="detail-stand">
          <Spine book={book} read={0} shelfHeight={roomy ? 312 : 240} pxPerPage={roomy ? 0.13 : 0.1} />
          <Cover book={book} />
        </div></div>
        <div className="detail-main">
          <h2 id={id}>{book.title}</h2>
          <p className="by">{book.author}</p>
          <BookFacts book={book} />
          <p className="description">{book.description ?? 'No description is available for this book.'}</p>
          <AddButtons book={book} onAdded={onClose} />
        </div>
      </div>
    </Dialog>
  );
}
