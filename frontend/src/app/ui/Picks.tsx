import { useState, type ReactElement } from 'react';
import { Link } from 'wouter';
import { useLibrary } from '../client/library';
import type { Book, Engine, Medium, Recommendation, ShelfBook } from '../client/types';
import { useLoad } from '../lib/hooks';
import { isSeries, plural } from '../lib/progress';
import { findCause, joinWords, unnamedThemes } from '../lib/recommend';
import { PreviewDialog } from '../screens/PreviewDialog';
import { AddButtons } from './AddButtons';
import { Cover } from './Cover';
import { Problem } from './Problem';

const ENGINE_NOTE: Record<Engine, string> = {
  learned: 'Ranked by models trained on what 38,000 readers loved and, for manga and manhwa, on what fans recommend to each other.',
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

function Pick({ pick, detailed, onPreview }: { pick: Recommendation; detailed: boolean; onPreview: (book: Book) => void }) {
  const { shelf } = useLibrary();
  const causes = pick.becauseOf.map((c) => findCause(c, shelf)).filter((c) => c !== undefined);
  const themes = unnamedThemes(pick);
  // The API's reasons name the shelf book themselves; saying it again above would be noise.
  const named = causes[0] !== undefined && pick.why.includes(causes[0].book.title);
  return (
    <li className="pick">
      <Cover book={pick.book} />
      <div className="pick-text">
        <h3>
          <button type="button" className="title title-button" onClick={() => onPreview(pick.book)}>
            {pick.book.title}
          </button>
        </h3>
        <p className="muted">{pick.book.author}</p>
        {isSeries(pick.book) && <p className="muted pick-kind">{pick.book.kind}{pick.book.pages ? `, ${plural(pick.book.pages, 'chapter')}` : ''}</p>}
        {detailed && pick.book.description && <p className="pick-about">{pick.book.description}</p>}
        <div className="why">
          {!named && <p>{causeLine(causes, pick.becauseOf.map((c) => c.title))}</p>}
          {pick.why && <p>{withLinks(pick.why, causes)}</p>}
          {detailed && themes.length > 0 && <p>Shared themes: {joinWords(themes)}.</p>}
        </div>
        <AddButtons book={pick.book} short />
      </div>
    </li>
  );
}

export function Picks({ limit, medium = 'all', detailed = false }: { limit: number; medium?: Medium; detailed?: boolean }) {
  const { client, tasteKey } = useLibrary();
  const [preview, setPreview] = useState<Book | null>(null);
  const { current, previous, retry } = useLoad(tasteKey ? `${limit}/${medium}/${tasteKey}` : null, (signal) => client.recommend(limit, medium, signal));

  if (current.state === 'error') return <Problem what="Suggestions didn’t load." error={current.error} onRetry={retry} />;
  const data = current.state === 'ready' ? current.data : previous;
  if (!data) return <p className="picks-wait muted" role="status">Comparing your shelf with other books</p>;
  if (!data.items.length) {
    return (
      <p>
        Nothing close enough to your shelf turned up. <Link href="/search">Add a book or two</Link> that you liked, and the list will fill in.
      </p>
    );
  }
  return (
    <>
      <ul className={detailed ? 'picks picks-detailed' : 'picks'} aria-busy={current.state === 'loading'}>
        {data.items.map((pick) => (
          <Pick key={pick.book.id} pick={pick} detailed={detailed} onPreview={setPreview} />
        ))}
      </ul>
      {detailed && <p className="muted engine">{ENGINE_NOTE[data.engine]}</p>}
      {preview && <PreviewDialog book={preview} onClose={() => setPreview(null)} />}
    </>
  );
}
