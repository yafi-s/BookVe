import { useState } from 'react';
import { Link } from 'wouter';
import { messageOf, useLibrary } from '../client/library';
import type { Book } from '../client/types';
import { useLoad, useTitle } from '../lib/hooks';
import { plural } from '../lib/progress';
import { Cover } from '../ui/Cover';
import { Problem } from '../ui/Problem';

/** An empty shelf: tap a few liked books and get suggestions straight away. */
export function FirstRun() {
  const { client, addMany, loadSample } = useLibrary();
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
      <div className="page screen welcome">
        <h1 tabIndex={-1}>Pick a few books you’ve liked</h1>
        <p className="lede">BookVe keeps track of what you read and suggests what to read next, always with a reason. There’s no account.</p>
        {client.loadSample && (
          <button type="button" className="link" disabled={busy} onClick={() => void run(loadSample)}>
            Look around with a sample shelf instead
          </button>
        )}
        {current.state === 'error' && <Problem what="The starter books didn’t load." error={current.error} onRetry={retry} />}
        <ul className="grid" aria-busy={current.state === 'loading'}>
          {current.state === 'ready' &&
            current.data.map((book) => (
              <li key={book.id}>
                <button type="button" className="tile" aria-pressed={picked.includes(book)} onClick={() => toggle(book)}>
                  <span className="tile-art">
                    <Cover book={book} />
                    <span className="tick" aria-hidden="true">
                    <svg viewBox="0 0 16 16" width="16" height="16"><path d="m3.500 8.500 3 3 6-7" fill="none" stroke="currentColor" strokeWidth="1.800" strokeLinecap="round" strokeLinejoin="round" /></svg>
                    </span>
                  </span>
                  <span className="sr-only">{`${book.title} by ${book.author}`}</span>
                  <span className="tile-text" aria-hidden="true">
                    <span className="title">{book.title}</span>
                    <span className="muted">{book.author}</span>
                  </span>
                </button>
              </li>
            ))}
        </ul>
        <p className="muted">
          None of these? <Link href="/search">Search for a book</Link>
        </p>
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
    </>
  );
}
