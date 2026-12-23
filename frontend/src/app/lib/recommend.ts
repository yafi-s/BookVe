import type { Book, Kind, Medium, Recommendation, ShelfBook } from '../client/types';
import { isSeries } from './progress';

export interface CatalogBook {
  id: string;
  title: string;
  author: string;
  kind?: Kind;
  total_pages: number | null;
  published_year?: number | null;
  categories?: string[];
  description?: string | null;
  cover_image_url?: string | null;
  neighbors: { id: string; score: number; shared_themes: string[]; share?: number }[];
}

export interface Catalog {
  model: string;
  /** Base64 of one signed byte per pair of books (first < second, in catalog order): how alike they rank the catalog, in percent. */
  taste?: string;
  books: CatalogBook[];
}

export const fromCatalog = (b: CatalogBook): Book => ({
  id: b.id,
  title: b.title,
  author: b.author,
  kind: b.kind ?? 'book',
  pages: b.total_pages || null,
  year: b.published_year ?? null,
  categories: b.categories ?? [],
  cover: b.cover_image_url ?? null,
  description: b.description ?? null,
});

// These follow backend/app/recommender: ranking.py, and learned/books.py for how alike two books must be.
/** Finished books say the most about taste; unread ones only say what someone was curious about. */
const WEIGHT = { Completed: 1, Reading: 0.8, 'To Read': 0.5 } as const;
const SAME_TASTE = 10;
const TASTE_FOCUS = 0.5;
const SPECIFIC_BONUS = 1;
const MAX_PER_AUTHOR = 2;

/** Groups shelf books that rank the catalog alike (average linkage). A catalog without that data gives one group. */
export function tastes(catalog: Catalog, shelf: ShelfBook[]): ShelfBook[][] {
  if (!catalog.taste) return shelf.length ? [shelf] : [];
  const bytes = atob(catalog.taste);
  const size = catalog.books.length;
  const row = new Map(catalog.books.map((b, i) => [b.id, i]));
  const alike = (a: ShelfBook, b: ShelfBook) => {
    const [i, j] = [row.get(a.book.id) ?? -1, row.get(b.book.id) ?? -1].sort((x, y) => x - y) as [number, number];
    if (i < 0 || i === j) return 0;
    return (bytes.charCodeAt((i * (2 * size - i - 1)) / 2 + j - i - 1) << 24) >> 24;
  };
  const groups = shelf.map((entry) => [entry]);
  for (;;) {
    let best = { value: SAME_TASTE, i: -1, j: -1 };
    for (let i = 0; i < groups.length; i++) {
      for (let j = i + 1; j < groups.length; j++) {
        const pairs = groups[i]!.flatMap((a) => groups[j]!.map((b) => alike(a, b)));
        const value = pairs.reduce((sum, v) => sum + v, 0) / pairs.length;
        if (value > best.value || (best.i < 0 && value === best.value)) best = { value, i, j };
      }
    }
    if (best.i < 0) return groups;
    groups[best.i]!.push(...groups.splice(best.j, 1)[0]!);
  }
}

interface Cause { entry: ShelfBook; score: number; themes: string[]; specific: boolean; share?: number }

/** The best weighted neighbour, plus a little for each other shelf book that agrees. */
const agreement = (causes: Cause[]) => causes.reduce((sum, c, i) => sum + (i === 0 ? c.score : c.score * 0.15), 0);

/**
 * Demo recommender. Each slot goes to the taste furthest below its share of the shelf, then to
 * the best book for that taste, with a penalty for repeating a cause or an author.
 */
export function recommendFromCatalog(catalog: Catalog, shelf: ShelfBook[], limit: number, medium: Medium = 'all'): Recommendation[] {
  const byId = new Map(catalog.books.map((b) => [b.id, b]));
  const owned = new Set(shelf.map((e) => e.book.id));
  const found = new Map<string, Cause[]>();
  // Asked for nothing in particular, manga leads to manga and books to books.
  const wanted = (book: CatalogBook, from: CatalogBook) => (medium === 'all' ? isSeries(book) === isSeries(from) : isSeries(book) === (medium === 'comics'));

  for (const entry of shelf) {
    const own = byId.get(entry.book.id);
    for (const n of own?.neighbors ?? []) {
      const book = byId.get(n.id);
      if (!book || owned.has(n.id) || !wanted(book, own!)) continue;
      const genres = book.categories ?? [];
      const sameGenre = genres.some((g) => own!.categories?.includes(g));
      const narrow = book.author === own!.author || n.shared_themes.some((t) => !genres.includes(t));
      const cause = { entry, score: n.score * WEIGHT[entry.status], themes: n.shared_themes, specific: sameGenre && narrow, share: n.share };
      found.set(n.id, [...(found.get(n.id) ?? []), cause]);
    }
  }
  for (const causes of found.values()) causes.sort((a, b) => b.score - a.score || a.entry.book.title.localeCompare(b.entry.book.title));

  const groups = tastes(catalog, shelf).map((entries) => ({
    entries,
    share: entries.reduce((sum, e) => sum + WEIGHT[e.status], 0),
    seats: 0,
    pool: [...found].flatMap(([id, all]) => {
      const causes = all.filter((c) => entries.includes(c.entry));
      return causes.length ? [{ id, causes, score: TASTE_FOCUS * agreement(causes) + (1 - TASTE_FOCUS) * agreement(all) }] : [];
    }),
  }));
  if (groups.length > 1) {
    // Books that agree are evidence in themselves; a taste of one book has a single link, so it had better be a narrow one.
    for (const { entries, pool } of groups) for (const c of pool) if (c.causes.some((x) => x.specific)) c.score += SPECIFIC_BONUS / entries.length;
  }

  const picks: Recommendation[] = [];
  const timesCause = new Map<string, number>();
  const timesAuthor = new Map<string, number>();
  const picked = new Set<string>();
  while (picks.length < limit) {
    const open = (g: (typeof groups)[number]) =>
      g.pool.filter((c) => !picked.has(c.id) && (timesAuthor.get(byId.get(c.id)!.author) ?? 0) < MAX_PER_AUTHOR);
    const value = (c: { id: string; causes: Cause[]; score: number }) =>
      c.score * 0.8 ** ((timesCause.get(c.causes[0]!.entry.id) ?? 0) + (timesAuthor.get(byId.get(c.id)!.author) ?? 0));
    const due = groups
      .map((g) => ({ g, best: open(g).sort((a, b) => value(b) - value(a) || a.id.localeCompare(b.id))[0], claim: g.share / (2 * g.seats + 1) }))
      .filter((x) => x.best)
      .sort((a, b) => b.claim - a.claim || value(b.best!) - value(a.best!))[0];
    if (!due) break;
    const pick = due.best!;
    due.g.seats += 1;
    picked.add(pick.id);
    const book = byId.get(pick.id)!;
    const [first, second] = pick.causes;
    const causes = second && second.score >= first!.score * 0.7 ? [first!, second] : [first!];
    timesCause.set(first!.entry.id, (timesCause.get(first!.entry.id) ?? 0) + 1);
    timesAuthor.set(book.author, (timesAuthor.get(book.author) ?? 0) + 1);
    picks.push({
      book: fromCatalog(book),
      becauseOf: causes.map((c) => ({ id: c.entry.id, title: c.entry.book.title })),
      sharedThemes: [...new Set(causes.flatMap((c) => c.themes))].slice(0, 4),
      share: first!.share,
      why: '',
    });
  }
  return picks;
}

export function findCause(cause: { id: string; title: string }, shelf: ShelfBook[]): ShelfBook | undefined {
  return (
    shelf.find((e) => e.id === cause.id || e.book.id === cause.id) ??
    shelf.find((e) => e.book.title.toLowerCase() === cause.title.toLowerCase())
  );
}

export function joinWords(words: string[]): string {
  if (words.length < 2) return words[0] ?? '';
  return `${words.slice(0, -1).join(', ')} and ${words.at(-1)}`;
}

/** Themes worth adding below the reason: not a genre, and not something the reason has said already. */
export const unnamedThemes = ({ why, sharedThemes, book }: Recommendation) =>
  sharedThemes.filter((t) => !book.categories.includes(t) && !why.toLowerCase().includes(t.toLowerCase()));
