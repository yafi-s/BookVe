import { useState, type CSSProperties } from 'react';
import type { Book } from '../client/types';
import { bindingFor, LETTER } from '../lib/binding';
import { clothVars } from '../lib/cloth';

/** The real cover when there is one that loads, otherwise a typeset one. Decorative. */
export function Cover({ book }: { book: Book }) {
  const [failed, setFailed] = useState<string | null>(null);
  if (book.cover && failed !== book.cover) {
    return (
      <span className="cover" aria-hidden="true">
        <img src={book.cover} alt="" loading="lazy" onError={() => setFailed(book.cover)} />
      </span>
    );
  }
  const { face, layout } = bindingFor(book);
  const title = book.title.length > 60 ? (book.title.split(/:\s/)[0] ?? book.title) : book.title;
  const longest = Math.max(...title.split(/\s+/).map((w) => w.length));
  const room = layout === 'title' ? 84 : 62;
  const size = Math.min(layout === 'initial' ? 15 : 21, 80 / (longest * LETTER[face]), Math.sqrt((84 * room) / (title.length * LETTER[face] * 1.35)));
  const initial = title.replace(/^(The|A|An) /, '').charAt(0);
  return (
    <span
      className="cover cover-set"
      data-face={face}
      data-layout={layout}
      style={{ ...clothVars(book), '--cover-size': `${size.toFixed(1)}cqw` } as CSSProperties}
      aria-hidden="true"
    >
      {layout === 'initial' && <span className="cover-initial">{initial}</span>}
      <span className="cover-title">{title}</span>
      <span className="cover-author">{book.author}</span>
    </span>
  );
}
