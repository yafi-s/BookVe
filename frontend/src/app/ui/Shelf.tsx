import { useLayoutEffect, useRef, useState, type CSSProperties, type PointerEvent, type FocusEvent } from 'react';
import { Link } from 'wouter';
import type { ShelfBook, Status } from '../client/types';
import { clothFor, clothVars } from '../lib/cloth';
import { useShelfScale } from '../lib/hooks';
import { fractionRead, progressText, STATUS_LABEL } from '../lib/progress';
import { Spine } from './Spine';

export type Group = [Status, ShelfBook[]];

/** Keeps the hover label inside the window when a book stands near either edge. */
export function aimLabel(e: PointerEvent<HTMLElement> | FocusEvent<HTMLElement>) {
  const box = e.currentTarget.getBoundingClientRect();
  const middle = box.left + box.width / 2;
  e.currentTarget.dataset.aim = middle < 150 ? 'start' : middle > window.innerWidth - 150 ? 'end' : 'middle';
}

export function Shelf({ groups, lifted }: { groups: Group[]; lifted: string[] }) {
  const { height, pxPerPage } = useShelfScale();
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);

  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const observer = new ResizeObserver(() => setWidth(el.clientWidth));
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  // A divider must not be left alone at the end of a row with its books on the next one.
  useLayoutEffect(() => {
    for (const divider of ref.current?.querySelectorAll<HTMLElement>('.divider') ?? []) {
      const lineBreak = divider.previousElementSibling as HTMLElement;
      const first = divider.nextElementSibling?.firstElementChild as HTMLElement | null;
      lineBreak.hidden = true;
      const alone = first && first.getBoundingClientRect().top - divider.getBoundingClientRect().top > height / 2;
      lineBreak.hidden = !alone;
    }
  }, [groups, width, height, pxPerPage]);

  return (
    <div className="case" style={{ '--shelf': `${height}px` } as CSSProperties}>
      <div className="case-inner" ref={ref}>
        {groups.map(([status, entries]) => (
          <section key={status} className="shelf-group" aria-labelledby={`group-${status}`}>
            <span className="row-break" hidden />
            <h2 className="divider" id={`group-${status}`}>
              <span>
                {STATUS_LABEL[status]} <span className="divider-count">{entries.length}</span>
              </span>
            </h2>
            {/* Lists drawn without bullets lose their role in Safari. */}
            {/* eslint-disable-next-line jsx-a11y/no-redundant-roles */}
            <ul role="list" className="shelf-books">
              {entries.map((entry) => (
                <li key={entry.id}>
                  <Link
                    href={`/book/${entry.id}`}
                    className="book"
                    data-lifted={lifted.includes(entry.id) || undefined}
                    onPointerEnter={aimLabel}
                    onFocus={aimLabel}
                  >
                    <span className="sr-only">{`${entry.book.title} by ${entry.book.author}. ${progressText(entry)}.`}</span>
                    <Spine book={entry.book} read={fractionRead(entry)} shelfHeight={height} pxPerPage={pxPerPage} ribbon={entry.status === 'Reading'} />
                    <span className="book-label" aria-hidden="true">
                      <strong>{entry.book.title}</strong>
                      <span>{entry.book.author}</span>
                      <span>{progressText(entry)}</span>
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        ))}
        <Link href="/search" className="slot">
          <span>Add a book</span>
        </Link>
      </div>
    </div>
  );
}

/** How to read the shelf. The bar is drawn at the same scale as the spines. */
export function ShelfKey({ entries }: { entries: ShelfBook[] }) {
  const { pxPerPage } = useShelfScale();
  const cloths = new Map(entries.map((e) => [clothFor(e.book).name, e.book]));
  return (
    <div className="key">
      <p className="key-scale">
        <span className="key-bar" style={{ width: 400 * pxPerPage }} aria-hidden="true" />
        400 pages thick. Colour fills up as you read.
      </p>
      <ul className="key-cloths" aria-label="Colours by subject">
        {[...cloths].map(([name, book]) => (
          <li key={name} style={clothVars(book) as CSSProperties}>
            <span className="swatch" aria-hidden="true" />
            {name}
          </li>
        ))}
      </ul>
    </div>
  );
}
