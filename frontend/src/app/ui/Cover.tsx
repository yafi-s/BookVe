import { useState, type CSSProperties } from 'react';
import type { Book } from '../client/types';

/** Quiet binding colours for books without a cover image. All carry white lettering at AA. */
const TONES = ['#23395b', '#2f4a3f', '#5a2a31', '#43464d', '#4b3a5c', '#5b4a2f', '#1f4d57'];

export function toneFor(book: Pick<Book, 'title'>): string {
  let hash = 0;
  for (const c of book.title) hash = (hash * 31 + c.charCodeAt(0)) >>> 0;
  return TONES[hash % TONES.length]!;
}

/** Open Library serves each cover in three sizes, named in the address. */
export const coverUrl = (url: string, size: 'M' | 'L') => url.replace(/-[SML]\.jpg$/, `-${size}.jpg`);

const failed = new Set<string>();

function useImage(book: Book, size: 'M' | 'L') {
  const url = book.cover && coverUrl(book.cover, size);
  const [, redraw] = useState(0);
  return {
    url: url && !failed.has(url) ? url : null,
    onError: () => {
      if (url) failed.add(url);
      redraw((n) => n + 1);
    },
  };
}

/** The cover at its own proportions, standing on the bottom edge of its box. Decorative: the title is always beside it. */
export function Cover({ book, size = 'L', eager = false }: { book: Book; size?: 'M' | 'L'; eager?: boolean }) {
  const { url, onError } = useImage(book, size);
  const [loaded, setLoaded] = useState(false);
  const title = book.title.length > 60 ? (book.title.split(/:\s/)[0] ?? book.title) : book.title;
  return (
    <span className="cover" data-loading={(url && !loaded) || undefined} aria-hidden="true">
      {url ? (
        <img src={url} alt="" loading={eager ? 'eager' : 'lazy'} onLoad={() => setLoaded(true)} onError={onError} />
      ) : (
        <span className="cover-plain" style={{ '--tone': toneFor(book) } as CSSProperties}>
          <span>{title}</span>
          <span>{book.author}</span>
        </span>
      )}
    </span>
  );
}

/** The cover's own colours, blurred past recognition, as the light behind a book. */
export function Glow({ book }: { book: Book }) {
  const { url, onError } = useImage(book, 'M');
  return (
    <span className="glow" aria-hidden="true" style={{ '--tone': toneFor(book) } as CSSProperties}>
      {url && <img src={url} alt="" onError={onError} />}
    </span>
  );
}
