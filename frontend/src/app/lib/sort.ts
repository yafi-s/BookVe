import type { ShelfBook } from '../client/types';
import { fractionRead } from './progress';

export const SORTS = { recent: 'Last updated', title: 'Title', author: 'Author', length: 'Length', progress: 'Progress' } as const;
export type Sort = keyof typeof SORTS;

const bare = (title: string) => title.replace(/^(the|a|an)\s+/i, '');
const lastName = (author: string) => author.split(',')[0]?.trim().split(/\s+/).at(-1) ?? author;

const COMPARE: Record<Sort, (a: ShelfBook, b: ShelfBook) => number> = {
  recent: (a, b) => b.updatedAt.localeCompare(a.updatedAt),
  title: (a, b) => bare(a.book.title).localeCompare(bare(b.book.title)),
  author: (a, b) => lastName(a.book.author).localeCompare(lastName(b.book.author)),
  length: (a, b) => (b.book.pages ?? 0) - (a.book.pages ?? 0),
  progress: (a, b) => (fractionRead(b) ?? 0) - (fractionRead(a) ?? 0),
};

export const sortShelf = (entries: ShelfBook[], sort: Sort) => [...entries].sort(COMPARE[sort]);
