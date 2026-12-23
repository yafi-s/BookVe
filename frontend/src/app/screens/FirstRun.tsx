import { useState, type CSSProperties } from 'react';
import { Link } from 'wouter';
import { messageOf, useLibrary } from '../client/library';
import type { Book } from '../client/types';
import { useLoad, useShelfScale, useTitle } from '../lib/hooks';
import { plural } from '../lib/progress';
import { Problem } from '../ui/Problem';
import { aimLabel } from '../ui/Shelf';
import { Spine } from '../ui/Spine';

/** An empty shelf: tap a few liked books and get suggestions straight away. */
export function FirstRun() {
  const { client, addMany, loadSample } = useLibrary();
  const { height, pxPerPage } = useShelfScale();
  const { current, retry } = useLoad('starters', () => client.starters());
  const [picked, setPicked] = useState<Book[]>([]);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  useTitle('BookVe');

  const toggle = (book: Book) => setPicked((all) => (all.includes(book) ? all.filter((b) => b !== book) : [...all, book]));

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setProblem(null);
    try {
      await action();
      window.scrollTo(0, 0);
    } catch (e) {
      setProblem(`Your shelf wasn’t saved. ${messageOf(e)} Try again.`);
      setBusy(false);
    }
  }

  return (
    <>
      <div className="page intro">
        <h1 tabIndex={-1}>Pick a few books you’ve liked</h1>
        <p className="lede">
          BookVe keeps your reading on a shelf like this one and suggests what to read next, with the reason for every suggestion. There’s no account.
        </p>
        {client.loadSample && (
          <button type="button" className="button quiet intro-sample" disabled={busy} onClick={() => void run(loadSample)}>
            Look around with a sample shelf
          </button>
        )}
      </div>
      {current.state === 'error' && <div className="page"><Problem what="The starter books didn’t load." error={current.error} onRetry={retry} /></div>}
      <div className="case" style={{ '--shelf': `${height}px` } as CSSProperties} aria-busy={current.state === 'loading'}>
        <ul className="case-inner">
          {current.state === 'ready' &&
            current.data.map((book) => (
              <li key={book.id}>
                <button
                  type="button"
                  className="book"
                  aria-pressed={picked.includes(book)}
                  data-lifted={picked.includes(book) || undefined}
                  onClick={() => toggle(book)}
                  onPointerEnter={aimLabel}
                  onFocus={aimLabel}
                >
                  <span className="sr-only">{`${book.title} by ${book.author}`}</span>
                  <Spine book={book} read={picked.includes(book) ? 1 : 0} shelfHeight={height} pxPerPage={pxPerPage} />
                  <span className="book-label" aria-hidden="true">
                    <strong>{book.title}</strong>
                    <span>{book.author}</span>
                  </span>
                </button>
              </li>
            ))}
        </ul>
      </div>
      <div className="pickbar">
        <div className="page">
          <p role="status">{picked.length ? `${plural(picked.length, 'book')} picked` : 'Pick at least one'}</p>
          <button type="button" className="button" disabled={!picked.length || busy} onClick={() => void run(() => addMany(picked, 'Completed'))}>
            {busy ? 'Putting them on your shelf' : 'See what to read next'}
          </button>
        </div>
        {problem && <p role="alert" className="page save-failed">{problem}</p>}
      </div>
      <p className="page intro-more">
        None of these? <Link href="/search">Search for a book</Link>
      </p>
    </>
  );
}
