import { Link } from 'wouter';
import type { ShelfBook } from '../client/types';
import { fractionRead, progressText } from '../lib/progress';
import { Cover } from './Cover';
import { Meter } from './Meter';

export function Library({ entries }: { entries: ShelfBook[] }) {
  return (
    <ul className="grid">
      {entries.map((entry) => (
        <li key={entry.id}>
          <Link href={`/book/${entry.id}`} className="tile">
            <Cover book={entry.book} />
            <span className="sr-only">{`${entry.book.title} by ${entry.book.author}. ${progressText(entry)}.`}</span>
            <span className="tile-text" aria-hidden="true">
              <span className="title">{entry.book.title}</span>
              <span className="muted">{entry.book.author}</span>
              {entry.status === 'Reading' && <Meter read={fractionRead(entry)} />}
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}
