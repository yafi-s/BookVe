import type { Book, ShelfBook, ShelfPatch, Status } from '../client/types';

/** Share of the book read, 0 to 1. null when it is in progress but its length is unknown. */
export function fractionRead(entry: Pick<ShelfBook, 'status' | 'pagesRead' | 'book'>): number | null {
  if (entry.status === 'Completed') return 1;
  if (entry.status === 'To Read') return 0;
  const { pages } = entry.book;
  if (!pages) return null;
  return Math.min(1, Math.max(0, entry.pagesRead / pages));
}

/**
 * Turns one change into the full change the shelf should end up with, so that status and
 * page number can never disagree. Same rules as the backend: page 0 is "To Read", the last
 * page is "Completed". An explicit status always wins.
 */
export function resolvePatch(entry: ShelfBook, patch: ShelfPatch): Required<ShelfPatch> {
  const { pages } = entry.book;
  const clamp = (n: number) => Math.max(0, Math.min(Math.round(n), pages ?? Number.MAX_SAFE_INTEGER));

  if (patch.status) {
    if (patch.status === 'To Read') return { status: 'To Read', pagesRead: 0 };
    if (patch.status === 'Completed') return { status: 'Completed', pagesRead: pages ?? entry.pagesRead };
    const page = clamp(patch.pagesRead ?? entry.pagesRead);
    // Going back to "Reading" from the last page means starting again.
    return { status: 'Reading', pagesRead: pages && page >= pages ? 0 : page };
  }
  if (patch.pagesRead === undefined) return { status: entry.status, pagesRead: entry.pagesRead };
  const page = clamp(patch.pagesRead);
  let status: Status = 'Reading';
  if (page === 0) status = 'To Read';
  else if (pages && page >= pages) status = 'Completed';
  return { status, pagesRead: page };
}

export const STATUS_LABEL: Record<Status, string> = { Reading: 'Reading', 'To Read': 'To read', Completed: 'Finished' };
export const STATUS_ORDER: Status[] = ['Reading', 'To Read', 'Completed'];

export const plural = (n: number, one: string, many = `${one}s`) => `${n.toLocaleString('en')} ${n === 1 ? one : many}`;

export const isSeries = (book: Pick<Book, 'kind'>) => book.kind !== undefined && book.kind !== 'book';
/** What a reader counts in: pages of a book, chapters of a series. */
export const unitOf = (book: Pick<Book, 'kind'>) => (isSeries(book) ? 'chapter' : 'page');
/** "Page 12" or "Chapter 12". */
export const place = (entry: Pick<ShelfBook, 'book' | 'pagesRead'>) => `${isSeries(entry.book) ? 'Chapter' : 'Page'} ${entry.pagesRead}`;

export function progressText(entry: ShelfBook): string {
  const { pages } = entry.book;
  if (entry.status === 'Completed') return 'Finished';
  if (entry.status === 'To Read') return pages ? `Not started, ${plural(pages, unitOf(entry.book))}` : 'Not started';
  if (!pages) return entry.pagesRead ? `On ${place(entry).toLowerCase()}, length unknown` : 'Reading, length unknown';
  return `${place(entry)} of ${pages}, ${Math.round((entry.pagesRead / pages) * 100)}%`;
}
