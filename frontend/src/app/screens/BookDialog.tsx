import { useEffect, useId, useRef, useState, type CSSProperties, type FormEvent } from 'react';
import { messageOf, useLibrary } from '../client/library';
import type { Note, ShelfBook, ShelfPatch, Status } from '../client/types';
import { plural, resolvePatch, STATUS_LABEL, STATUS_ORDER, place, unitOf } from '../lib/progress';
import { Cover, Glow } from '../ui/Cover';
import { Dialog } from '../ui/Dialog';
import { BookFacts } from '../ui/BookFacts';

const SAVE_DELAY_MS = 450;

export function BookDialog({ entry, onClose }: { entry: ShelfBook; onClose: () => void }) {
  const { update, remove } = useLibrary();
  const id = useId();
  const { pages } = entry.book;

  // The change being made shows at once; `draft` clears when the save lands or fails.
  const [draft, setDraft] = useState<Required<ShelfPatch> | null>(null);
  const [typed, setTyped] = useState<string | null>(null);
  const [saveState, setSaveState] = useState<{ text: string; failed?: boolean }>({ text: '' });
  const queued = useRef<{ timer: number; run: () => Promise<void> } | null>(null);
  const shown = { ...entry, ...draft };

  function change(patch: ShelfPatch, delay = 0) {
    const next = resolvePatch(entry, patch);
    setDraft(next);
    if (queued.current) window.clearTimeout(queued.current.timer);
    const run = async () => {
      queued.current = null;
      try {
        await update(entry, next);
        setSaveState({ text: 'Saved' });
      } catch (e) {
        setSaveState({ text: `Not saved, so this went back to how it was. ${messageOf(e)}`, failed: true });
      }
      if (!queued.current) setDraft(null);
    };
    queued.current = { run, timer: window.setTimeout(() => void run(), delay) };
  }

  // Closing right after a change must not lose it.
  useEffect(
    () => () => {
      if (!queued.current) return;
      window.clearTimeout(queued.current.timer);
      void queued.current.run();
    },
    [],
  );

  function commitTyped() {
    const page = Number.parseInt(typed ?? '', 10);
    if (Number.isFinite(page) && page !== shown.pagesRead) change({ pagesRead: page });
    setTyped(null);
  }

  return (
    <Dialog labelledBy={`${id}-title`} onClose={onClose}>
      <div className="detail">
        <div className="detail-art">
          <Glow book={entry.book} />
          <Cover book={entry.book} eager />
        </div>
        <div className="detail-main">
          <h2 id={`${id}-title`} tabIndex={-1}>{entry.book.title}</h2>
          <p className="detail-author">{entry.book.author}</p>
          <BookFacts book={entry.book} />

          <fieldset className="tabs">
            <legend className="sr-only">Status</legend>
            {STATUS_ORDER.map((status: Status) => (
              <label key={status}>
                <input type="radio" name={`${id}-status`} checked={shown.status === status} onChange={() => change({ status })} />
                <span>{STATUS_LABEL[status]}</span>
              </label>
            ))}
          </fieldset>

          <div className="progress">
            <div className="progress-page">
              <label htmlFor={`${id}-page`}>I’m on {unitOf(entry.book)}</label>
              <input
                id={`${id}-page`}
                type="text"
                inputMode="numeric"
                pattern="[0-9]*"
                autoComplete="off"
                value={typed ?? shown.pagesRead}
                onChange={(e) => setTyped(e.target.value.replace(/\D/g, ''))}
                onBlur={commitTyped}
                onKeyDown={(e) => e.key === 'Enter' && commitTyped()}
              />
              {pages ? <span>of {pages}</span> : <span>(length unknown)</span>}
            </div>
            {pages && (
              <input
                type="range"
                className="pages"
                aria-label={`${place(shown).split(' ')[0]} reached`}
                aria-valuetext={`${place(shown)} of ${pages}`}
                min={0}
                max={pages}
                value={shown.pagesRead}
                style={{ '--at': `${(shown.pagesRead / pages) * 100}%` } as CSSProperties}
                onChange={(e) => {
                  setTyped(null);
                  change({ pagesRead: Number(e.target.value) }, SAVE_DELAY_MS);
                }}
              />
            )}
            <p className={saveState.failed ? 'save-failed' : 'muted'}>
              {!saveState.failed && pages && `${Math.round((shown.pagesRead / pages) * 100)}% read, ${plural(pages - shown.pagesRead, unitOf(entry.book))} left. `}
              <span role="status">{draft ? 'Saving' : saveState.text}</span>
            </p>
          </div>

          <Notes entry={entry} />

          <button
            type="button"
            className="link danger"
            onClick={() => {
              onClose();
              remove(entry);
            }}
          >
            Remove from shelf
          </button>
        </div>
      </div>
    </Dialog>
  );
}

const when = new Intl.DateTimeFormat('en', { day: 'numeric', month: 'long', year: 'numeric' });
const dateOf = (note: Note) => {
  const date = new Date(note.createdAt);
  return Number.isNaN(date.valueOf()) ? '' : when.format(date);
};

function Notes({ entry }: { entry: ShelfBook }) {
  const { addNote, removeNote } = useLibrary();
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const box = useRef<HTMLTextAreaElement>(null);
  const id = useId();

  async function attempt(action: () => Promise<void>, failure: string) {
    setBusy(true);
    setProblem(null);
    try {
      await action();
    } catch (e) {
      setProblem(`${failure} ${messageOf(e)}`);
    }
    setBusy(false);
    box.current?.focus();
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    const note = text.trim();
    if (!note || busy) return;
    void attempt(async () => {
      await addNote(entry, note);
      setText('');
    }, 'Your note wasn’t saved. It is still in the box.');
  }

  return (
    <section className="notes" aria-labelledby={`${id}-h`}>
      <h3 id={`${id}-h`}>Notes</h3>
      {entry.notes.length > 0 && (
        <ul>
          {entry.notes.map((note) => (
            <li key={note.id}>
              <p>{note.text}</p>
              <p className="note-foot">
                <time dateTime={note.createdAt}>{dateOf(note)}</time>
                <button
                  type="button"
                  className="link"
                  disabled={busy}
                  aria-label={`Delete note: ${note.text.slice(0, 40)}`}
                  onClick={() => void attempt(() => removeNote(entry, note.id), 'The note wasn’t deleted.')}
                >
                  Delete
                </button>
              </p>
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={submit}>
        <label htmlFor={`${id}-t`} className="sr-only">New note</label>
        <textarea
          ref={box}
          id={`${id}-t`}
          rows={2}
          placeholder="Something to remember about this book"
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => (e.metaKey || e.ctrlKey) && e.key === 'Enter' && submit(e)}
        />
        <button type="submit" className="button" disabled={!text.trim() || busy}>
          Add note
        </button>
      </form>
      {problem && <p role="alert" className="save-failed">{problem}</p>}
    </section>
  );
}
