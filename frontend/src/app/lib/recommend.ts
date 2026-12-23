import type { Book, Recommendation, ShelfBook } from '../client/types';

export interface CatalogBook {
  id: string;
  title: string;
  author: string;
  total_pages: number | null;
  published_year?: number | null;
  categories?: string[];
  description?: string | null;
  cover_image_url?: string | null;
  neighbors: { id: string; score: number; shared_themes: string[] }[];
}

export interface Catalog {
  model: string;
  books: CatalogBook[];
}

export const fromCatalog = (b: CatalogBook): Book => ({
  id: b.id,
  title: b.title,
  author: b.author,
  pages: b.total_pages || null,
  year: b.published_year ?? null,
  categories: b.categories ?? [],
  cover: b.cover_image_url ?? null,
  description: b.description ?? null,
});

/** Finished books say the most about taste; unread ones only say what someone was curious about. */
const WEIGHT = { Completed: 1, Reading: 0.9, 'To Read': 0.6 } as const;

/**
 * Demo recommender. A candidate scores its best weighted neighbour plus a little for each
 * other shelf book that agrees. Picks are then made one at a time, with a penalty for
 * repeating a cause or an author, so one book cannot explain the whole list.
 */
export function recommendFromCatalog(catalog: Catalog, shelf: ShelfBook[], limit: number): Recommendation[] {
  const byId = new Map(catalog.books.map((b) => [b.id, b]));
  const owned = new Set(shelf.map((e) => e.book.id));
  const candidates = new Map<string, { causes: { entry: ShelfBook; score: number; themes: string[] }[] }>();

  for (const entry of shelf) {
    for (const n of byId.get(entry.book.id)?.neighbors ?? []) {
      if (owned.has(n.id) || !byId.has(n.id)) continue;
      const found = candidates.get(n.id) ?? { causes: [] };
      found.causes.push({ entry, score: n.score * WEIGHT[entry.status], themes: n.shared_themes });
      candidates.set(n.id, found);
    }
  }

  const pool = [...candidates].map(([id, { causes }]) => {
    causes.sort((a, b) => b.score - a.score || a.entry.book.title.localeCompare(b.entry.book.title));
    const score = causes.reduce((sum, c, i) => sum + (i === 0 ? c.score : c.score * 0.15), 0);
    return { id, causes, score };
  });

  const picks: Recommendation[] = [];
  const timesCause = new Map<string, number>();
  const timesAuthor = new Map<string, number>();
  while (picks.length < limit && pool.length) {
    const value = (c: (typeof pool)[number]) =>
      c.score * 0.8 ** ((timesCause.get(c.causes[0]!.entry.id) ?? 0) + (timesAuthor.get(byId.get(c.id)!.author) ?? 0));
    pool.sort((a, b) => value(b) - value(a) || a.id.localeCompare(b.id));
    const pick = pool.shift()!;
    const book = byId.get(pick.id)!;
    const [first, second] = pick.causes;
    const causes = second && second.score >= first!.score * 0.7 ? [first!, second] : [first!];
    timesCause.set(first!.entry.id, (timesCause.get(first!.entry.id) ?? 0) + 1);
    timesAuthor.set(book.author, (timesAuthor.get(book.author) ?? 0) + 1);
    picks.push({
      book: fromCatalog(book),
      becauseOf: causes.map((c) => ({ id: c.entry.id, title: c.entry.book.title })),
      sharedThemes: [...new Set(causes.flatMap((c) => c.themes))].slice(0, 4),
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
