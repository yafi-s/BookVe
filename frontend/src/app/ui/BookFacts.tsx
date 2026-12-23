import type { Book } from '../client/types';
import { isSeries, plural, unitOf } from '../lib/progress';

/** One plain sentence of facts, leaving out whatever is not known. */
export function BookFacts({ book }: { book: Book }) {
  const facts = [
    isSeries(book) ? `${book.kind![0]!.toUpperCase()}${book.kind!.slice(1)}` : null,
    book.categories[0],
    book.pages ? plural(book.pages, unitOf(book)) : isSeries(book) ? null : 'length unknown',
    book.year ? `${book.year}` : null,
  ].filter(Boolean);
  return <p className="muted">{facts.join(', ')}</p>;
}
