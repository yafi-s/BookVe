import { useState, type CSSProperties, type ReactElement } from 'react';
import { Link } from 'wouter';
import { useLibrary } from '../client/library';
import type { Book, Engine, Recommendation, ShelfBook } from '../client/types';
import { useLoad, useMediaQuery } from '../lib/hooks';
import { fractionRead } from '../lib/progress';
import { findCause, joinWords, unnamedThemes } from '../lib/recommend';
import { PreviewDialog } from '../screens/PreviewDialog';
import { AddButtons } from './AddButtons';
import { Cover } from './Cover';
import { Problem } from './Problem';
import { Spine } from './Spine';

const ENGINE_NOTE: Record<Engine, string> = {
  local: 'Matched by an embedding model that compares what the books are about.',
  lexical: 'Matched by shared words and subjects in the book descriptions.',
  llm: 'Chosen and explained by a language model that was given your shelf.',
  placeholder: 'Placeholder matches: tags written by hand for this demo, not the output of a model.',
};

const VERB = { Completed: 'you finished', Reading: 'you’re reading', 'To Read': 'you want to read' } as const;

function causeLine(causes: ShelfBook[], names: string[]) {
  if (!causes.length) return names.length ? <>Because of {joinWords(names)}</> : null;
  return (
    <>
      Because{' '}
      {causes.map((c, i) => (
        <span key={c.id}>
          {i > 0 && ' and '}
          {(i === 0 || causes[0]?.status !== c.status) && `${VERB[c.status]} `}
          <Link href={`/book/${c.id}`}>{c.book.title}</Link>
        </span>
      ))}
    </>
  );
}

/** Turns each shelf title in a reason into a link to that book. */
function withLinks(why: string, causes: ShelfBook[]) {
  let parts: (string | ReactElement)[] = [why];
  for (const cause of causes) {
    parts = parts.flatMap((part) => {
      const at = typeof part === 'string' ? part.indexOf(cause.book.title) : -1;
      if (typeof part !== 'string' || at < 0) return [part];
      return [part.slice(0, at), <Link key={cause.id} href={`/book/${cause.id}`}>{cause.book.title}</Link>, part.slice(at + cause.book.title.length)];
    });
  }
  return parts;
}

function Pick({ pick, onPoint, onPreview }: { pick: Recommendation; onPoint: (ids: string[]) => void; onPreview: (book: Book) => void }) {
  const { shelf } = useLibrary();
  const causes = pick.becauseOf.map((c) => findCause(c, shelf)).filter((c) => c !== undefined);
  const roomy = useMediaQuery('(min-width: 480px)');
  const themes = unnamedThemes(pick);
  // The API's reasons name the shelf book themselves; saying it again above would be noise.
  const named = causes[0] !== undefined && pick.why.includes(causes[0].book.title);
  const ids = causes.map((c) => c.id);
  return (
    <li className="pick" onPointerEnter={() => onPoint(ids)} onPointerLeave={() => onPoint([])} onFocus={() => onPoint(ids)} onBlur={() => onPoint([])}>
      <div className="pick-stand" aria-hidden="true">
        {causes.slice(0, 2).map((c) => (
          <Spine key={c.id} book={c.book} read={fractionRead(c)} shelfHeight={roomy ? 290 : 248} pxPerPage={0.11} ribbon={c.status === 'Reading'} />
        ))}
        <Cover book={pick.book} />
      </div>
      <div className="talker">
        {!named && <p className="talker-cause">{causeLine(causes, pick.becauseOf.map((c) => c.title))}</p>}
        <h3>
          <button type="button" className="title-button" onClick={() => onPreview(pick.book)}>
            {pick.book.title}
          </button>
        </h3>
        <p className="by">{pick.book.author}</p>
        {pick.why && <p className="why">{withLinks(pick.why, causes)}</p>}
        {themes.length > 0 && <p className="muted">Shared themes: {joinWords(themes)}.</p>}
        <AddButtons book={pick.book} short />
      </div>
    </li>
  );
}

interface Props {
  limit: number;
  /** Told which shelf books caused the suggestion being looked at. */
  onPoint?: (ids: string[]) => void;
}

export function Picks({ limit, onPoint = () => {} }: Props) {
  const { client, tasteKey } = useLibrary();
  const [preview, setPreview] = useState<Book | null>(null);
  const { current, previous, retry } = useLoad(tasteKey ? `${limit}/${tasteKey}` : null, (signal) => client.recommend(limit, signal));

  if (current.state === 'error') return <div className="page"><Problem what="Suggestions didn’t load." error={current.error} onRetry={retry} /></div>;
  const data = current.state === 'ready' ? current.data : previous;
  if (!data) {
    return (
      <div className="picks" style={{ '--count': limit } as CSSProperties}>
        <p className="page muted" role="status">Comparing your shelf with other books</p>
      </div>
    );
  }
  if (!data.items.length) {
    return (
      <p className="page">
        Nothing close enough to your shelf turned up. <Link href="/search">Add a book or two</Link> that you liked, and the list will fill in.
      </p>
    );
  }
  return (
    <>
      <ul className="picks" aria-busy={current.state === 'loading'}>
        {data.items.map((pick) => (
          <Pick key={pick.book.id} pick={pick} onPoint={onPoint} onPreview={setPreview} />
        ))}
      </ul>
      <p className="page muted engine">{ENGINE_NOTE[data.engine]}</p>
      {preview && <PreviewDialog book={preview} onClose={() => setPreview(null)} />}
    </>
  );
}
