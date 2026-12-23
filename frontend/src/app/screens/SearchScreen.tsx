import { useEffect, useId, useRef, useState, type KeyboardEvent } from 'react';
import { useLocation } from 'wouter';
import { useLibrary } from '../client/library';
import type { Book } from '../client/types';
import { useLoad, useTitle } from '../lib/hooks';
import { plural } from '../lib/progress';
import { AddButtons } from '../ui/AddButtons';
import { BookFacts } from '../ui/BookFacts';
import { Cover } from '../ui/Cover';
import { Problem } from '../ui/Problem';
import { PreviewDialog } from './PreviewDialog';

const TYPING_PAUSE_MS = 180;

function useDebounced(value: string, ms: number) {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setSettled(value), ms);
    return () => window.clearTimeout(timer);
  }, [value, ms]);
  return settled;
}

export function SearchScreen({ query }: { query: string }) {
  const { client } = useLibrary();
  const [, navigate] = useLocation();
  const [text, setText] = useState(query);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const [preview, setPreview] = useState<Book | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const id = useId();
  useTitle(query ? `Search: ${query}` : 'Add a book');

  useEffect(() => input.current?.focus(), []);

  const settled = useDebounced(text.trim(), TYPING_PAUSE_MS);
  const wanted = open && settled.length >= 2 ? settled : null;
  const suggestions = useLoad(wanted, (signal) => client.suggest(wanted ?? '', signal));
  const options = wanted && suggestions.current.state === 'ready' ? suggestions.current.data : [];
  const showList = open && options.length > 0;
  const results = useLoad(query || null, (signal) => client.search(query, signal));

  function submit() {
    const q = text.trim();
    setOpen(false);
    if (q) navigate(`/search/${encodeURIComponent(q)}`);
  }

  function choose(book: Book) {
    setOpen(false);
    setActive(-1);
    setPreview(book);
  }

  function onKeyDown(e: KeyboardEvent) {
    if (e.key === 'Escape' && open) {
      e.preventDefault();
      setOpen(false);
      setActive(-1);
    } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      if (!showList) return setOpen(true);
      const step = e.key === 'ArrowDown' ? 1 : -1;
      // -1 is the text box itself, so the arrows can always lead back to it.
      setActive((i) => ((i + 1 + step + options.length + 1) % (options.length + 1)) - 1);
    } else if (e.key === 'Enter' && showList && options[active]) {
      e.preventDefault();
      choose(options[active]);
    }
  }

  return (
    <div className="page screen search">
      <h1 tabIndex={-1}>Add a book</h1>
      <form
        role="search"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <label htmlFor={`${id}-q`}>Title, author or ISBN</label>
        <div className="search-row">
          <div className="combo">
            <input
              ref={input}
              id={`${id}-q`}
              type="text"
              role="combobox"
              aria-expanded={showList}
              aria-controls={`${id}-list`}
              aria-autocomplete="list"
              aria-activedescendant={showList && active >= 0 ? `${id}-${active}` : undefined}
              autoComplete="off"
              autoCapitalize="off"
              spellCheck={false}
              enterKeyHint="search"
              value={text}
              onChange={(e) => {
                setText(e.target.value);
                setOpen(true);
                setActive(-1);
              }}
              onKeyDown={onKeyDown}
              onBlur={() => setOpen(false)}
            />
            <ul id={`${id}-list`} role="listbox" aria-label="Suggestions" className="combo-list" hidden={!showList}>
              {options.map((book, i) => (
                // The text box keeps focus and handles the keys; this is the pointer route.
                // eslint-disable-next-line jsx-a11y/click-events-have-key-events
                <li
                  key={book.id}
                  id={`${id}-${i}`}
                  role="option"
                  aria-selected={i === active}
                  onPointerDown={(e) => e.preventDefault()}
                  onClick={() => choose(book)}
                >
                  <Cover book={book} size="M" />
                  <span>
                    <span className="title">{book.title}</span>
                    <span className="muted">{book.author}</span>
                  </span>
                </li>
              ))}
            </ul>
          </div>
          <button type="submit" className="button" disabled={!text.trim()}>Search</button>
        </div>
        <p className="muted hint" role="status">
          {wanted && suggestions.current.state === 'ready' && !options.length && `No quick matches for “${wanted}”. Press Search to look further.`}
          {wanted && suggestions.current.state === 'error' && 'Quick matches aren’t available right now. Press Search to try the full search.'}
        </p>
      </form>

      {/* Always present, so screen readers hear the count when it arrives. */}
      <div role="status">
        {query && results.current.state === 'loading' && <p className="muted">Searching for “{query}”</p>}
        {query && results.current.state === 'ready' && (
          <h2 id={`${id}-r`}>
            {results.current.data.length ? `${plural(results.current.data.length, 'book')} for “${query}”` : `No books found for “${query}”`}
          </h2>
        )}
      </div>
      {query && results.current.state === 'error' && <Problem what={`The search for “${query}” didn’t finish.`} error={results.current.error} onRetry={results.retry} />}
      {query && results.current.state === 'ready' && (
        <section aria-labelledby={`${id}-r`}>
          {results.current.data.length === 0 && (
            <p>
              {client.mode === 'demo'
                ? 'The demo only knows a small, fixed set of books. Try “Le Guin”, “history” or “mystery”.'
                : 'Check the spelling, or search for the author’s name instead.'}
            </p>
          )}
          <ul className="results">
            {results.current.data.map((book) => (
              <li key={book.id}>
                <Cover book={book} />
                <div>
                  <h3>
                    <button type="button" className="title title-button" onClick={() => setPreview(book)}>{book.title}</button>
                  </h3>
                  <p className="muted">{book.author}</p>
                  <BookFacts book={book} />
                  <AddButtons book={book} />
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}
      {preview && <PreviewDialog book={preview} onClose={() => setPreview(null)} />}
    </div>
  );
}
