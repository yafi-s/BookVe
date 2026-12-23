import { describe, expect, it } from 'vitest';
import { demoReason } from '../client/demoClient';
import { fractionRead, progressText, resolvePatch } from './progress';
import catalogJson from '../../demo/catalog.json';
import { recommendFromCatalog, tastes, unnamedThemes, type Catalog } from './recommend';
import { searchBooks } from './search';
import { aBook, anEntry } from './testing';
import { coverUrl } from '../ui/Cover';

describe('progress', () => {
  it('keeps status and page in step', () => {
    const e = anEntry({ status: 'Reading', pagesRead: 100 });
    expect(resolvePatch(e, { pagesRead: 0 })).toEqual({ status: 'To Read', pagesRead: 0 });
    expect(resolvePatch(e, { pagesRead: 9999 })).toEqual({ status: 'Completed', pagesRead: 400 });
    expect(resolvePatch(e, { status: 'Completed' })).toEqual({ status: 'Completed', pagesRead: 400 });
    expect(resolvePatch(e, { status: 'To Read' })).toEqual({ status: 'To Read', pagesRead: 0 });
  });
  it('restarts a finished book that is being read again', () => {
    expect(resolvePatch(anEntry({ status: 'Completed', pagesRead: 400 }), { status: 'Reading' })).toEqual({ status: 'Reading', pagesRead: 0 });
  });
  it('does not invent a percentage when the length is unknown', () => {
    const e = anEntry({ book: aBook({ pages: null }), status: 'Reading', pagesRead: 40 });
    expect(fractionRead(e)).toBeNull();
    expect(progressText(e)).toBe('On page 40, length unknown');
    expect(resolvePatch(e, { pagesRead: 5000 })).toEqual({ status: 'Reading', pagesRead: 5000 });
  });
});

describe('series', () => {
  it('counts in chapters', () => {
    const e = anEntry({ book: aBook({ kind: 'manhwa', pages: 200 }), status: 'Reading', pagesRead: 50 });
    expect(progressText(e)).toBe('Chapter 50 of 200, 25%');
    expect(progressText({ ...e, status: 'To Read' })).toBe('Not started, 200 chapters');
  });
});

describe('covers', () => {
  it('asks Open Library for the size needed and leaves other addresses alone', () => {
    expect(coverUrl('https://covers.openlibrary.org/b/id/42-L.jpg', 'M')).toBe('https://covers.openlibrary.org/b/id/42-M.jpg');
    expect(coverUrl('https://books.google.com/books/content?id=x&img=1', 'M')).toBe('https://books.google.com/books/content?id=x&img=1');
  });
});

describe('demo recommender', () => {
  const book = (id: string, author: string, neighbors: [string, number, string[]?][]) => ({
    id, title: id.toUpperCase(), author, total_pages: 100, neighbors: neighbors.map(([n, score, t]) => ({ id: n, score, shared_themes: t ?? ['x'] })),
  });
  const catalog: Catalog = {
    model: 'test',
    books: [
      book('a', 'A', [['c', 0.9], ['d', 0.85], ['b', 0.99]]),
      book('b', 'B', [['e', 0.7, ['y']], ['c', 0.8, ['z']]]),
      book('c', 'C', []), book('d', 'D', []), book('e', 'E', []),
    ],
  };
  const on = (id: string, status: 'Completed' | 'To Read' = 'Completed') => anEntry({ id: `s-${id}`, book: aBook({ id, title: id.toUpperCase() }), status });

  it('never suggests a book already on the shelf and names every cause', () => {
    const picks = recommendFromCatalog(catalog, [on('a'), on('b')], 6);
    expect(picks.map((p) => p.book.id)).toEqual(['c', 'e', 'd']);
    expect(picks[0]?.becauseOf.map((c) => c.id)).toEqual(['s-a', 's-b']);
    expect(picks[0]?.sharedThemes).toEqual(['x', 'z']);
  });
  it('lets one cause explain only so much before another gets a turn', () => {
    // On score alone d (0.85) beats e (0.7), but "a" has already explained c.
    expect(recommendFromCatalog(catalog, [on('a'), on('b')], 2).map((p) => p.book.id)).toEqual(['c', 'e']);
  });
  it('counts a finished book for more than an unread one', () => {
    expect(recommendFromCatalog(catalog, [on('a', 'To Read'), on('b')], 1)[0]?.becauseOf[0]?.id).toBe('s-b');
  });
  it('keeps manga and books apart unless the other one is asked for', () => {
    const mixed: Catalog = {
      model: 'test',
      books: [book('a', 'A', [['m', 0.9], ['c', 0.5]]), { ...book('m', 'M', [['n', 0.9], ['c', 0.8]]), kind: 'manga' }, { ...book('n', 'N', []), kind: 'manhwa' }, book('c', 'C', [])],
    };
    const ids = (shelf: string[], medium?: 'all' | 'books' | 'comics') => recommendFromCatalog(mixed, shelf.map((id) => on(id)), 6, medium).map((p) => p.book.id);
    expect(ids(['a'])).toEqual(['c']);
    expect(ids(['m'])).toEqual(['n']);
    expect(ids(['a'], 'comics')).toEqual(['m']);
    expect(ids(['m'], 'books')).toEqual(['c']);
  });
  it('drops genres and themes the reason already names', () => {
    expect(unnamedThemes({ book: aBook(), why: 'Both follow Politics closely.', becauseOf: [], sharedThemes: ['politics', 'desert', 'Science Fiction'] })).toEqual(['desert']);
  });
});

describe('demo recommender on the real catalog', () => {
  const real = catalogJson as Catalog;
  const finished = (...titles: string[]) =>
    titles.map((title) => {
      const { id, author, categories = [] } = real.books.find((b) => b.title === title)!;
      return anEntry({ id: `s-${id}`, book: aBook({ id, title, author, categories }), status: 'Completed' });
    });
  const causes = (shelf: ReturnType<typeof finished>) => recommendFromCatalog(real, shelf, 6).map((p) => p.becauseOf[0]!.title);

  it('gives three distinct tastes two picks each, science fiction included', () => {
    const shelf = finished('Dune', 'The Night Circus', 'Beloved');
    expect(tastes(real, shelf)).toHaveLength(3);
    expect(causes(shelf).sort()).toEqual(['Beloved', 'Beloved', 'Dune', 'Dune', 'The Night Circus', 'The Night Circus']);
    const forDune = recommendFromCatalog(real, shelf, 6).filter((p) => p.becauseOf[0]!.title === 'Dune');
    expect(forDune.some((p) => p.book.categories.includes('Science Fiction'))).toBe(true);
  });
  it.each([
    [['Dune', 'Foundation', 'Hyperion'], 'Science Fiction'],
    [['Pride and Prejudice', 'Emma', 'Persuasion'], 'Classics'],
    [['And Then There Were None', 'The Big Sleep', 'The Hound of the Baskervilles'], 'Mystery'],
  ])('keeps %j as one taste', (titles, genre) => {
    const shelf = finished(...titles);
    expect(tastes(real, shelf)).toHaveLength(1);
    expect(recommendFromCatalog(real, shelf, 6).filter((p) => p.book.categories.includes(genre)).length).toBeGreaterThanOrEqual(3);
  });
});

describe('demo reason', () => {
  it('gives the share of readers when it says something', () => {
    const reason = (share: number) => demoReason({ book: aBook(), why: '', becauseOf: [{ id: '1', title: 'Emma' }], sharedThemes: ['wit'], share });
    expect(reason(43)).toBe('43% of readers who loved it loved this too. In common: wit.');
    expect(reason(4)).toBe('In common: wit.');
  });
  const pick = (sharedThemes: string[]) => demoReason({ book: aBook(), why: '', becauseOf: [{ id: '1', title: 'Emma' }], sharedThemes });
  it('says only what the two books share, and does not pass a genre off as a theme', () => {
    expect(pick(['politics', 'Science Fiction'])).toBe('In common: politics.');
    expect(pick(['Science Fiction'])).toBe('Also science fiction.');
    expect(pick([])).toBe('');
  });
});

describe('demo search', () => {
  const books = [aBook(), aBook({ id: '2', title: 'The Hobbit', author: 'J. R. R. Tolkien' }), aBook({ id: '3', title: 'Beloved', author: 'Gabriel García Márquez' })];
  it('ignores accents, word order and leading articles', () => {
    expect(searchBooks(books, 'marquez garcia', 5).map((b) => b.id)).toEqual(['3']);
    expect(searchBooks(books, 'hobbit', 5).map((b) => b.id)).toEqual(['2']);
    expect(searchBooks(books, '  ', 5)).toEqual([]);
    expect(searchBooks(books, 'bit', 5)).toEqual([]);
  });
});
