import { useMemo, useState } from 'react';
import { Link } from 'wouter';
import { useLibrary } from '../client/library';
import type { Status } from '../client/types';
import { useTitle } from '../lib/hooks';
import { plural, STATUS_LABEL, STATUS_ORDER } from '../lib/progress';
import { sortShelf, SORTS, type Sort } from '../lib/sort';
import { Library } from '../ui/Library';
import { Picks } from '../ui/Picks';
import { ReadingNow } from '../ui/ReadingNow';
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
  const [view, setView] = useState(() => remembered('bookve_view', ['covers', 'list'], 'covers'));
  const [sort, setSort] = useState(() => remembered('bookve_sort', Object.keys(SORTS), 'recent') as Sort);
  const [filter, setFilter] = useState<Status | 'All'>('All');
  useTitle('Your shelf');

  const reading = useMemo(() => sortShelf(shelf.filter((e) => e.status === 'Reading'), 'recent'), [shelf]);
  const count = (s: Status | 'All') => (s === 'All' ? shelf.length : shelf.filter((e) => e.status === s).length);
  // The last book with a status can leave while its filter is on.
  const active = count(filter) ? filter : 'All';
  const entries = useMemo(() => sortShelf(shelf.filter((e) => active === 'All' || e.status === active), sort), [shelf, active, sort]);

  return (
    <>
      <h1 tabIndex={-1} className="sr-only">Your shelf</h1>
      <ReadingNow entries={reading} />
      <section aria-labelledby="next" className="page block">
        <div className="block-head">
          <h2 id="next">What to read next</h2>
          <Link href="/recommendations">More suggestions</Link>
        </div>
        <Picks limit={6} />
      </section>
      <section aria-labelledby="library" className="page block">
        <div className="block-head">
          <h2 id="library">{plural(shelf.length, 'book')} on your shelf</h2>
        </div>
        <div className="tools">
          <fieldset className="tabs">
            <legend className="sr-only">Show</legend>
            {(['All', ...STATUS_ORDER] as const).filter(count).map((s) => (
              <label key={s}>
                <input type="radio" name="filter" checked={active === s} onChange={() => setFilter(s)} />
                <span>
                  {s === 'All' ? 'All' : STATUS_LABEL[s]} <span className="count">{count(s)}</span>
                </span>
              </label>
            ))}
          </fieldset>
          <div className="tools-end">
            <label className="sort">
              <span className="sr-only">Sort by</span>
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
            <fieldset className="tabs">
              <legend className="sr-only">View as</legend>
              {(['covers', 'list'] as const).map((v) => (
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
                  <span>{v === 'covers' ? 'Covers' : 'List'}</span>
                </label>
              ))}
            </fieldset>
          </div>
        </div>
        {view === 'covers' ? <Library entries={entries} /> : <ShelfTable entries={entries} />}
      </section>
    </>
  );
}
