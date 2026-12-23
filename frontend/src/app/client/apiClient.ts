import { resolvePatch } from '../lib/progress';
import { loadCatalog, pickStarters } from './demoClient';
import { ClientError, type Book, type BookveClient, type Engine, type Kind, type Note, type ShelfBook, type Status } from './types';

const SESSION_KEY = 'bookve_session_id';
const TIMEOUT_MS = 30_000;

// Wire shapes, as sent by backend/app/schemas. Newer fields are optional.
interface WireBook {
  isbn: string;
  title: string;
  author: string;
  total_pages?: number | null;
  cover_image_url?: string | null;
  description?: string | null;
  categories?: string[] | null;
  published_year?: number | null;
  published_date?: string | null;
  kind?: Kind;
}
interface WireNote {
  note_id: string;
  text: string;
  created_at: string;
}
interface WireEntry {
  id: string;
  book_ref_id: string;
  pages_read: number;
  status: string;
  notes?: WireNote[];
  added_at: string;
  last_updated: string;
  book_metadata?: WireBook | null;
}
interface WireRecommendations {
  engine?: Engine;
  recommendations: (Omit<WireBook, 'isbn'> & {
    id: string;
    why?: string | null;
    because_of?: { book_id: string; title: string }[];
    shared_themes?: string[];
  })[];
}

const yearOf = (b: Partial<WireBook>) => b.published_year ?? (Number(/\d{4}/.exec(b.published_date ?? '')?.[0]) || null);
// Google Books still hands out http:// covers, which browsers block on https pages.
const secure = (url?: string | null) => url?.replace(/^http:\/\//, 'https://') || null;

const toBook = (b: Omit<WireBook, 'isbn'>, id: string): Book => ({
  id,
  title: b.title,
  author: b.author,
  kind: b.kind ?? 'book',
  pages: b.total_pages || null,
  year: yearOf(b),
  categories: b.categories ?? [],
  cover: secure(b.cover_image_url),
  description: b.description?.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim() || null,
});
// The backend sends UTC without saying so, which browsers would read as local time.
const utc = (time: string) => (/T.*(Z|[+-]\d\d:?\d\d)$/.test(time) || !time.includes('T') ? time : `${time}Z`);
const toNote = (n: WireNote): Note => ({ id: n.note_id, text: n.text, createdAt: utc(n.created_at) });
const toEntry = (e: WireEntry): ShelfBook => ({
  id: e.id,
  book: toBook(e.book_metadata ?? { title: 'Untitled book', author: 'Unknown author' }, e.book_metadata?.isbn ?? e.book_ref_id),
  pagesRead: e.pages_read,
  status: (['Reading', 'Completed'].includes(e.status) ? e.status : 'To Read') as Status,
  notes: (e.notes ?? []).map(toNote),
  addedAt: utc(e.added_at),
  updatedAt: utc(e.last_updated),
});

export function createApiClient(baseUrl: string): BookveClient {
  const root = `${baseUrl.replace(/\/+$/, '')}/api/v1`;
  let session: Promise<string> | null = null;

  async function send<T>(path: string, init: RequestInit = {}): Promise<T> {
    const timeout = AbortSignal.timeout(TIMEOUT_MS);
    let response: Response;
    try {
      response = await fetch(root + path, {
        ...init,
        headers: { ...(init.body ? { 'Content-Type': 'application/json' } : {}), ...init.headers },
        signal: init.signal ? AbortSignal.any([init.signal, timeout]) : timeout,
      });
    } catch (cause) {
      if (init.signal?.aborted) throw cause;
      if (timeout.aborted) throw new ClientError('timeout', 'The BookVe server took too long to answer.');
      if (!navigator.onLine) throw new ClientError('offline', 'You’re offline.');
      throw new ClientError('unreachable', 'The BookVe server can’t be reached.');
    }
    if (!response.ok) {
      const detail = await response.json().then((b: { detail?: unknown }) => b.detail, () => null);
      if (response.status >= 500) throw new ClientError('server', `The BookVe server had a problem (error ${response.status}).`);
      throw new ClientError('rejected', typeof detail === 'string' ? detail : `The server refused the request (error ${response.status}).`);
    }
    return (response.status === 204 ? undefined : await response.json()) as T;
  }

  function getSession(): Promise<string> {
    const saved = localStorage.getItem(SESSION_KEY);
    if (saved) return Promise.resolve(saved);
    // One request even when several calls start together.
    session ??= send<{ session_id: string }>('/session/', { method: 'POST' })
      .then(({ session_id }) => {
        localStorage.setItem(SESSION_KEY, session_id);
        return session_id;
      })
      .finally(() => (session = null));
    return session;
  }

  async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
    return send<T>(path, { ...init, headers: { 'X-Session-ID': await getSession() } });
  }
  const put = (id: string, body: object) => call<WireEntry>(`/books/${id}`, { method: 'PUT', body: JSON.stringify(body) }).then(toEntry);

  async function update(entry: ShelfBook, patch: Parameters<BookveClient['update']>[1]) {
    const next = resolvePatch(entry, patch);
    const saved = await put(entry.id, { pages_read: next.pagesRead, status: next.status });
    // Older backends derive status from the page number and ignore the one sent.
    return saved.status === next.status ? saved : put(entry.id, { status: next.status });
  }

  return {
    mode: 'api',
    getShelf: async () => (await call<{ books: WireEntry[] }>('/dashboard/')).books.map(toEntry),
    suggest: async (q, signal) =>
      (await call<WireBook[]>(`/books/search/predictive?q=${encodeURIComponent(q)}&limit=7`, { signal })).map((b) => toBook(b, b.isbn)),
    search: async (q, signal) => (await call<WireBook[]>(`/books/search?q=${encodeURIComponent(q)}`, { signal })).map((b) => toBook(b, b.isbn)),
    starters: async () => pickStarters(await loadCatalog()),
    async add(book, status) {
      const body = { isbn: book.id, title: book.title, author: book.author, total_pages: book.pages, cover_image_url: book.cover };
      const entry = toEntry(await call<WireEntry>('/books/', { method: 'POST', body: JSON.stringify(body) }));
      return status === entry.status ? entry : update(entry, { status });
    },
    update,
    remove: async (id, leaving) => void (await call(`/books/${id}`, { method: 'DELETE', keepalive: leaving })),
    addNote: async (id, text) => toNote(await call<WireNote>(`/books/${id}/notes`, { method: 'POST', body: JSON.stringify({ text }) })),
    removeNote: async (id, noteId) => void (await call(`/books/${id}/notes/${noteId}`, { method: 'DELETE' })),
    async recommend(limit, medium, signal) {
      const wire = await call<WireRecommendations>(`/recommendations/?limit=${limit}&kind=${medium}`, { signal });
      return {
        engine: wire.engine ?? 'lexical',
        items: wire.recommendations.map((r) => ({
          book: toBook(r, r.id),
          why: r.why ?? '',
          becauseOf: (r.because_of ?? []).map((c) => ({ id: c.book_id, title: c.title })),
          sharedThemes: r.shared_themes ?? [],
        })),
      };
    },
  };
}
