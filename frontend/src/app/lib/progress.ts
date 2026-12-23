import type { ShelfBook, ShelfPatch, Status } from '../client/types';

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

export function progressText(entry: ShelfBook): string {
  const { pages } = entry.book;
  if (entry.status === 'Completed') return 'Finished';
  if (entry.status === 'To Read') return pages ? `Not started, ${plural(pages, 'page')}` : 'Not started';
  if (!pages) return entry.pagesRead ? `On page ${entry.pagesRead}, length unknown` : 'Reading, length unknown';
  return `Page ${entry.pagesRead} of ${pages}, ${Math.round((entry.pagesRead / pages) * 100)}%`;
}

/** The page heading: what is on the shelf, as one sentence. */
export function shelfSentence(entries: ShelfBook[]): string {
  const reading = entries.filter((e) => e.status === 'Reading');
  const left = reading.reduce((sum, e) => sum + Math.max(0, (e.book.pages ?? 0) - e.pagesRead), 0);
  const total = `${plural(entries.length, 'book')} on your shelf`;
  const finished = entries.filter((e) => e.status === 'Completed').length;
  let rest = '';
  if (reading.length && left) rest = `, ${plural(left, 'page')} left in the ${reading.length === 1 ? 'one' : reading.length} you’re reading`;
  else if (finished === entries.length) rest = finished === 1 ? ', finished' : ', all finished';
  else if (finished) rest = `, ${finished} finished`;
  // Non-breaking, so a line never ends between a number and what it counts.
  return (total + rest).replace(/(\d) /g, '$1\u00a0');
}
