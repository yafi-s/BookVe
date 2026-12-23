import { Link } from 'wouter';
import type { ShelfBook } from '../client/types';
import { fractionRead, place, plural, progressText, unitOf } from '../lib/progress';
import { Cover, Glow } from './Cover';
import { Meter } from './Meter';

/** The book most recently picked up, large, with the others beside it. */
export function ReadingNow({ entries }: { entries: ShelfBook[] }) {
  const [now, ...others] = entries;
  if (!now) return null;
  const { book } = now;
  const note = now.notes.at(-1);
  const left = book.pages ? book.pages - now.pagesRead : null;
  return (
    <section className="now" aria-labelledby="now">
      <Glow key={book.id} book={book} />
      <div className="page now-inner">
        <Cover book={book} eager />
        <div className="now-text">
          <p id="now">Reading now</p>
          <h2>{book.title}</h2>
          <p className="now-author">{book.author}</p>
          {note && <blockquote>{note.text}</blockquote>}
          <div className="now-progress">
            <Meter read={fractionRead(now)} />
            <p>
              {book.pages ? `${place(now)} of ${book.pages}` : place(now)}
              {left !== null && <span>{plural(left, unitOf(book))} left</span>}
            </p>
          </div>
          <Link href={`/book/${now.id}`} className="button">
            Update {unitOf(book)}<span className="sr-only"> in {book.title}</span>
          </Link>
        </div>
        {others.length > 0 && (
          <div className="now-others">
            <h3>Also reading</h3>
            <ul>
              {others.slice(0, 3).map((e) => (
                <li key={e.id}>
                  <Link href={`/book/${e.id}`}>
                    <Cover book={e.book} size="M" />
                    <span>
                      <span className="title">{e.book.title}</span>
                      <span className="now-small">{progressText(e)}</span>
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </section>
  );
}
