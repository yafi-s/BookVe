import type { Book } from '../client/types';

export const fold = (s: string) => s.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();

/** Every word must start a word of the title, author or subjects. Title starts rank first. */
export function searchBooks(books: Book[], query: string, limit: number): Book[] {
  const q = fold(query);
  if (!q) return [];
  const words = q.split(' ');
  return books
    .map((book, i) => {
      const title = fold(book.title);
      const author = fold(book.author);
      const all = ` ${title} ${author} ${fold(book.categories.join(' '))}`;
      if (!words.every((w) => all.includes(` ${w}`))) return null;
      const bare = title.replace(/^(the|a|an) /, '');
      const score = title === q ? 5 : title.startsWith(q) || bare.startsWith(q) ? 4 : title.includes(q) ? 3 : author.includes(q) ? 2 : 1;
      return { book, score, i };
    })
    .filter((r) => r !== null)
    .sort((a, b) => b.score - a.score || a.i - b.i)
    .slice(0, limit)
    .map((r) => r.book);
}
