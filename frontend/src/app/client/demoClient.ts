import { fromCatalog, joinWords, recommendFromCatalog, type Catalog } from '../lib/recommend';
import { resolvePatch } from '../lib/progress';
import { searchBooks } from '../lib/search';
import { ClientError, type Book, type BookveClient, type Note, type Recommendation, type ShelfBook, type Status } from './types';

const KEY = 'bookve_demo_shelf_v1';

const STARTER_TITLES = [
  'Dune', 'Pride and Prejudice', 'Solo Leveling', 'The Hobbit', 'Fullmetal Alchemist', 'Fruits Basket', 'Berserk', 'The Immortal Life of Henrietta Lacks', 'The Secret History', 'Never Let Me Go',
  'Beloved', 'And Then There Were None', 'The Left Hand of Darkness', 'One Hundred Years of Solitude', 'The Night Circus',
  'Guns, Germs, and Steel', 'Jane Eyre', 'Neuromancer', 'Meditations', 'The Name of the Rose', 'Wolf Hall', 'Gone Girl',
];

/** Title, status, share read, note. */
const SAMPLE: [string, Status, number, string?][] = [
  ['Wolf Hall', 'Reading', 0.38, 'Cromwell is “he” even when it isn’t obvious. Slower than I expected, and better for it.'],
  ['The Left Hand of Darkness', 'Reading', 0.72, 'The weeks alone on the ice are the best part so far.'],
  ['The Omnivore\'s Dilemma', 'Reading', 0.15],
  ['Hyperion', 'To Read', 0],
  ['Anna Karenina', 'To Read', 0],
  ['Solo Leveling', 'Reading', 0.45, 'Read forty chapters on one train ride.'],
  ['Fullmetal Alchemist', 'Completed', 1],
  ['Dune', 'Completed', 1, 'The dinner scene does more politics than most whole novels.'],
  ['The Night Circus', 'Completed', 1],
  ['The Name of the Rose', 'Completed', 1],
  ['Never Let Me Go', 'Completed', 1],
  ['Guns, Germs, and Steel', 'Completed', 1],
];

export async function loadCatalog(): Promise<Catalog> {
  return (await import('../../demo/catalog.json')).default as Catalog;
}

export function pickStarters(catalog: Catalog, count = 21): Book[] {
  const named = STARTER_TITLES.map((t) => catalog.books.find((b) => b.title === t)).filter((b) => b !== undefined);
  const rest = catalog.books.filter((b) => !named.includes(b) && b.neighbors.length > 0);
  return [...named, ...rest].slice(0, count).map(fromCatalog);
}

/** The reason, built only from what the catalog says the books share. */
export function demoReason({ book, sharedThemes, share }: Recommendation): string {
  const said = share && share >= 10 ? `${share}% of readers who loved it loved this too. ` : '';
  const isGenre = (theme: string) => book.categories.includes(theme);
  const themes = sharedThemes.filter((t) => !isGenre(t));
  if (themes.length) return `${said}In common: ${joinWords(themes.slice(0, 3))}.`;
  if (said) return said.trim();
  // A genre alone is thin evidence, so it is stated as just that.
  return sharedThemes.length ? `Also ${joinWords(sharedThemes.map((t) => t.toLowerCase()))}.` : '';
}

export function createDemoClient(getCatalog = loadCatalog, storage: () => Storage = () => localStorage): BookveClient {
  const read = (): ShelfBook[] => {
    let raw: string | null;
    try {
      raw = storage().getItem(KEY);
    } catch {
      throw new ClientError('storage', 'This browser is blocking site storage.');
    }
    if (!raw) return [];
    try {
      const saved: unknown = JSON.parse(raw);
      return Array.isArray(saved) ? (saved as ShelfBook[]) : [];
    } catch {
      return [];
    }
  };
  const write = (shelf: ShelfBook[]) => {
    try {
      storage().setItem(KEY, JSON.stringify(shelf));
    } catch {
      throw new ClientError('storage', 'This browser refused to save the change.');
    }
  };
  const edit = <T>(id: string, change: (entry: ShelfBook) => T): T => {
    const shelf = read();
    const entry = shelf.find((e) => e.id === id);
    if (!entry) throw new ClientError('rejected', 'That book is no longer on your shelf.');
    const result = change(entry);
    entry.updatedAt = new Date().toISOString();
    write(shelf);
    return result;
  };
  const books = async () => (await getCatalog()).books.map(fromCatalog);
  const makeEntry = (book: Book, status: Status, pagesRead: number, note?: string, age = 0): ShelfBook => {
    const at = new Date(Date.now() - age * 86_400_000).toISOString();
    const notes = note ? [{ id: crypto.randomUUID(), text: note, createdAt: at }] : [];
    return { id: crypto.randomUUID(), book, status, pagesRead, notes, addedAt: at, updatedAt: at };
  };

  return {
    mode: 'demo',
    getShelf: async () => read(),
    suggest: async (q) => searchBooks(await books(), q, 7),
    search: async (q) => searchBooks(await books(), q, 40),
    starters: async () => pickStarters(await getCatalog()),
    async add(book, status) {
      const shelf = read();
      if (shelf.some((e) => e.book.id === book.id)) throw new ClientError('rejected', `${book.title} is already on your shelf.`);
      const entry = makeEntry(book, status, status === 'Completed' ? (book.pages ?? 0) : 0);
      write([entry, ...shelf]);
      return entry;
    },
    update: async (entry, patch) => edit(entry.id, (e) => Object.assign(e, resolvePatch(e, patch))),
    remove: async (id) => write(read().filter((e) => e.id !== id)),
    addNote: async (id, text) =>
      edit(id, (e) => {
        const note: Note = { id: crypto.randomUUID(), text, createdAt: new Date().toISOString() };
        e.notes.push(note);
        return note;
      }),
    removeNote: async (id, noteId) =>
      edit(id, (e) => {
        e.notes = e.notes.filter((n) => n.id !== noteId);
      }),
    async recommend(limit, medium) {
      const catalog = await getCatalog();
      const items = recommendFromCatalog(catalog, read(), limit, medium).map((r) => ({ ...r, why: demoReason(r) }));
      return { engine: catalog.model.startsWith('placeholder') ? 'placeholder' : 'learned', items };
    },
    async loadSample() {
      const catalog = await getCatalog();
      const chosen = SAMPLE.flatMap(([title, ...rest]) => {
        const book = catalog.books.find((b) => b.title === title);
        return book ? [[fromCatalog(book), ...rest] as const] : [];
      });
      const entries = chosen.map(([book, status, share, note], i) => makeEntry(book, status, Math.round((book.pages ?? 0) * share), note, i * 9));
      write(entries);
      return entries;
    },
  };
}
