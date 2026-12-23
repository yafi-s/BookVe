import { useState } from 'react';
import { Link } from 'wouter';
import { messageOf, useLibrary } from '../client/library';
import type { Book, Status } from '../client/types';

const WORDS: Record<Status, string> = { 'To Read': 'Want to read', Reading: 'Reading it', Completed: 'Finished it' };

/** Puts a book on the shelf. `short` offers only "Want to read". */
export function AddButtons({ book, short = false, onAdded }: { book: Book; short?: boolean; onAdded?: () => void }) {
  const { shelf, add, say } = useLibrary();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const owned = shelf.find((e) => e.book.id === book.id);

  if (owned) {
    return (
      <p className="owned">
        On your shelf. <Link href={`/book/${owned.id}`}>Open it</Link>
      </p>
    );
  }

  async function put(status: Status) {
    setBusy(true);
    setProblem(null);
    try {
      await add(book, status);
      say(`${book.title} is on your shelf.`);
      onAdded?.();
    } catch (e) {
      setProblem(`${book.title} wasn’t added. ${messageOf(e)}`);
    }
    setBusy(false);
  }

  const choices: Status[] = short ? ['To Read'] : ['To Read', 'Reading', 'Completed'];
  return (
    <div className="add">
      {choices.map((status, i) => (
        <button key={status} type="button" className={i === 0 ? 'button' : 'button quiet'} disabled={busy} onClick={() => void put(status)}>
          {WORDS[status]}
          <span className="sr-only">: {book.title}</span>
        </button>
      ))}
      {problem && <p role="alert" className="save-failed">{problem}</p>}
    </div>
  );
}
