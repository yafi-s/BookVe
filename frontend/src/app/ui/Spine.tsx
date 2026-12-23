import type { CSSProperties } from 'react';
import type { Book } from '../client/types';
import { bindingFor, fitTitle, shortTitle, spineWidth, surname } from '../lib/binding';
import { clothVars } from '../lib/cloth';

interface Props {
  book: Book;
  /** 0 to 1, or null when it is being read but has no known length. */
  read: number | null;
  shelfHeight: number;
  pxPerPage: number;
  /** Shows the ribbon at the page reached. */
  ribbon?: boolean;
}

/** A drawn book spine. Decorative: whatever wraps it must carry the accessible name. */
export function Spine({ book, read, shelfHeight, pxPerPage, ribbon = false }: Props) {
  const binding = bindingFor(book);
  const width = spineWidth(book.pages, pxPerPage);
  const height = Math.round(shelfHeight * binding.height);
  const title = shortTitle(book.title);
  const author = surname(book.author);
  const small = shelfHeight < 200;

  const authorSize = small ? 10 : 12;
  const authorAcross = width >= author.length * authorSize * 0.62 + 10;
  const authorRoom = authorAcross ? authorSize + 22 : author.length * authorSize * 0.58 + 22;
  const fit = fitTitle(title, binding.face, height - authorRoom - 34, width - 10, small ? 22 : 34);

  const style = {
    ...clothVars(book),
    width,
    height,
    '--read': `${Math.round((read ?? 0) * 1000) / 10}%`,
    '--title-size': `${fit.size}px`,
    '--author-size': `${authorSize}px`,
  } as CSSProperties;

  const lettering = (
    <>
      <span className="spine-title" data-lines={fit.lines}>{title}</span>
      <span className="spine-author" data-across={authorAcross || undefined}>{author}</span>
    </>
  );

  return (
    <span className="spine" data-face={binding.face} data-trim={binding.trim} style={style} aria-hidden="true">
      <span className="spine-face spine-unread">{lettering}</span>
      <span className="spine-face spine-read">{lettering}</span>
      {ribbon && <span className="spine-ribbon" />}
    </span>
  );
}

