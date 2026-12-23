import type { Book } from '../client/types';
import { plural } from '../lib/progress';

/** One plain sentence of facts, leaving out whatever is not known. */
export function BookFacts({ book }: { book: Book }) {
  const facts = [
    book.categories[0],
    book.pages ? plural(book.pages, 'page') : 'length unknown',
    book.year ? `${book.year}` : null,
  ].filter(Boolean);
  return <p className="muted">{facts.join(', ')}</p>;
}
