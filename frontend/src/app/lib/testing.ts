import type { Book, ShelfBook } from '../client/types';

export const aBook = (over: Partial<Book> = {}): Book => ({
  id: 'dune', title: 'Dune', author: 'Frank Herbert', pages: 400, year: 1965, categories: ['Science Fiction'], cover: null, description: null, ...over,
});
export const anEntry = (over: Partial<ShelfBook> = {}): ShelfBook => ({
  id: 'entry-1', book: aBook(), pagesRead: 0, status: 'To Read', notes: [], addedAt: '2026-01-01T00:00:00Z', updatedAt: '2026-01-01T00:00:00Z', ...over,
});
