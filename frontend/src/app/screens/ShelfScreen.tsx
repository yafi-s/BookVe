import { useMemo, useState } from 'react';
import { Link } from 'wouter';
import { useLibrary } from '../client/library';
import type { ShelfBook } from '../client/types';
import { useMediaQuery, useTitle } from '../lib/hooks';
import { shelfSentence, STATUS_ORDER } from '../lib/progress';
import { sortShelf, SORTS, type Sort } from '../lib/sort';
import { Picks } from '../ui/Picks';
import { Shelf, ShelfKey, type Group } from '../ui/Shelf';
import { ShelfTable } from '../ui/ShelfTable';

const remembered = (key: string, allowed: readonly string[], fallback: string) => {
  try {
    const value = localStorage.getItem(key);
    return value && allowed.includes(value) ? value : fallback;
  } catch {
    return fallback;
  }
};
const remember = (key: string, value: string) => {
  try {
    localStorage.setItem(key, value);
  } catch {
    // Not remembering a view choice is harmless.
  }
};

export function ShelfScreen() {
  const { shelf } = useLibrary();
  const [view, setView] = useState(() => remembered('bookve_view', ['spines', 'list'], 'spines'));
  const [sort, setSort] = useState(() => remembered('bookve_sort', Object.keys(SORTS), 'recent') as Sort);
  const [lifted, setLifted] = useState<string[]>([]);
  const three = useMediaQuery('(min-width: 1000px)');
  const two = useMediaQuery('(min-width: 640px)');
  useTitle('Your shelf');

  const groups = useMemo<Group[]>(
    () => STATUS_ORDER.map((s): [typeof s, ShelfBook[]] => [s, sortShelf(shelf.filter((e) => e.status === s), sort)]).filter(([, entries]) => entries.length),
    [shelf, sort],
  );

  return (
    <>
      <div className="page shelf-head">
        <h1 tabIndex={-1}>{shelfSentence(shelf)}</h1>
        <div className="shelf-tools">
          <fieldset className="choice small">
            <legend className="sr-only">Show the shelf as</legend>
            {(['spines', 'list'] as const).map((v) => (
              <label key={v}>
                <input
                  type="radio"
                  name="view"
                  checked={view === v}
                  onChange={() => {
                    setView(v);
                    remember('bookve_view', v);
                  }}
                />
                <span>{v === 'spines' ? 'Spines' : 'List'}</span>
              </label>
            ))}
          </fieldset>
          <label className="sort">
            Sort by{' '}
            <select
              value={sort}
              onChange={(e) => {
                setSort(e.target.value as Sort);
                remember('bookve_sort', e.target.value);
              }}
            >
              {Object.entries(SORTS).map(([key, label]) => (
                <option key={key} value={key}>{label}</option>
              ))}
            </select>
          </label>
        </div>
      </div>
      {view === 'spines' ? (
        <>
          <Shelf groups={groups} lifted={lifted} />
          <div className="page"><ShelfKey entries={shelf} /></div>
        </>
      ) : (
        <ShelfTable entries={groups.flatMap(([, entries]) => entries)} />
      )}
      <section aria-labelledby="next" className="next">
        <div className="page section-head">
          <h2 id="next">What to read next</h2>
          <Link href="/recommendations">See all suggestions</Link>
        </div>
        <Picks limit={three || !two ? 3 : 2} onPoint={setLifted} />
      </section>
    </>
  );
}
