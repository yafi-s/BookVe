import { createContext, use, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { ClientError, type Book, type BookveClient, type ShelfBook, type ShelfPatch, type Status } from './types';

const LAST_SHELF_KEY = 'bookve_last_shelf';
export const UNDO_MS = 10_000;

export const messageOf = (error: unknown) => (error instanceof Error ? error.message : 'Something unexpected went wrong.');
const lostContact = (error: unknown) => error instanceof ClientError && ['offline', 'unreachable', 'timeout'].includes(error.kind);

interface Removal {
  entry: ShelfBook;
}

interface Library {
  client: BookveClient;
  status: 'loading' | 'ready' | 'error';
  error: unknown;
  shelf: ShelfBook[];
  /** Set when `shelf` is the copy saved on the last visit because the server can't be reached. */
  stale: unknown;
  /** Changes whenever suggestions would. A removal counts only once it is final. */
  tasteKey: string;
  removed: ShelfBook | null;
  notice: string | null;
  say(message: string | null): void;
  reload(): Promise<void>;
  add(book: Book, status: Status): Promise<ShelfBook>;
  addMany(books: Book[], status: Status): Promise<void>;
  update(entry: ShelfBook, patch: ShelfPatch): Promise<void>;
  remove(entry: ShelfBook): void;
  undoRemove(): void;
  addNote(entry: ShelfBook, text: string): Promise<void>;
  removeNote(entry: ShelfBook, noteId: string): Promise<void>;
  loadSample(): Promise<void>;
}

const LibraryContext = createContext<Library | null>(null);

export function useLibrary(): Library {
  const library = use(LibraryContext);
  if (!library) throw new Error('useLibrary needs a LibraryProvider');
  return library;
}

export function LibraryProvider({ client, children }: { client: BookveClient; children: ReactNode }) {
  const [status, setStatus] = useState<Library['status']>('loading');
  const [error, setError] = useState<unknown>(null);
  const [stale, setStale] = useState<unknown>(null);
  // What the server holds. A book waiting out its undo period is still in here.
  const [saved, setSaved] = useState<ShelfBook[]>([]);
  const [removal, setRemoval] = useState<Removal | null>(null);
  const [notice, say] = useState<string | null>(null);
  const pending = useRef<{ entry: ShelfBook; timer: number } | null>(null);

  const replace = (entry: ShelfBook) => setSaved((all) => all.map((e) => (e.id === entry.id ? entry : e)));

  const load = useCallback(async () => {
    try {
      const shelf = await client.getShelf();
      setSaved(shelf);
      setStale(null);
      setStatus('ready');
      if (client.mode === 'api') localStorage.setItem(LAST_SHELF_KEY, JSON.stringify(shelf));
    } catch (e) {
      const copy = client.mode === 'api' && lostContact(e) ? localStorage.getItem(LAST_SHELF_KEY) : null;
      if (copy) {
        setSaved(JSON.parse(copy) as ShelfBook[]);
        setStale(e);
        setStatus('ready');
      } else {
        setError(e);
        setStatus('error');
      }
    }
  }, [client]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- state is set after the request, not during the effect
    void load();
  }, [load]);

  const finishRemoval = useCallback(
    async (leaving = false) => {
      const current = pending.current;
      if (!current) return;
      window.clearTimeout(current.timer);
      pending.current = null;
      setRemoval(null);
      try {
        await client.remove(current.entry.id, leaving);
        setSaved((all) => all.filter((e) => e.id !== current.entry.id));
      } catch (e) {
        say(`${current.entry.book.title} is back on your shelf because it couldn’t be removed. ${messageOf(e)}`);
      }
    },
    [client],
  );

  useEffect(() => {
    const onLeave = () => void finishRemoval(true);
    const onBack = () => void load();
    window.addEventListener('pagehide', onLeave);
    window.addEventListener('online', onBack);
    return () => {
      window.removeEventListener('pagehide', onLeave);
      window.removeEventListener('online', onBack);
    };
  }, [finishRemoval, load]);

  const value = useMemo<Library>(() => {
    const add: Library['add'] = async (book, to) => {
      // Adding back the book that is being removed is the same as undoing.
      if (pending.current?.entry.book.id === book.id) await finishRemoval();
      const entry = await client.add(book, to);
      setSaved((all) => [entry, ...all]);
      return entry;
    };
    return {
      client,
      status,
      error,
      stale,
      shelf: removal ? saved.filter((e) => e.id !== removal.entry.id) : saved,
      tasteKey: saved.map((e) => `${e.book.id}:${e.status}`).sort().join('|'),
      removed: removal?.entry ?? null,
      notice,
      say,
      add,
      async reload() {
        if (status === 'error') setStatus('loading');
        await load();
      },
      async addMany(books, to) {
        // One at a time: the backend looks each book up, and the order is kept.
        for (const book of [...books].reverse()) await add(book, to);
      },
      update: async (entry, patch) => replace(await client.update(entry, patch)),
      remove(entry) {
        void finishRemoval();
        pending.current = { entry, timer: window.setTimeout(() => void finishRemoval(), UNDO_MS) };
        say(null);
        setRemoval({ entry });
      },
      undoRemove() {
        if (pending.current) window.clearTimeout(pending.current.timer);
        pending.current = null;
        setRemoval(null);
      },
      async addNote(entry, text) {
        const note = await client.addNote(entry.id, text);
        setSaved((all) => all.map((e) => (e.id === entry.id ? { ...e, notes: [...e.notes, note] } : e)));
      },
      async removeNote(entry, noteId) {
        await client.removeNote(entry.id, noteId);
        setSaved((all) => all.map((e) => (e.id === entry.id ? { ...e, notes: e.notes.filter((n) => n.id !== noteId) } : e)));
      },
      async loadSample() {
        if (client.loadSample) setSaved(await client.loadSample());
      },
    };
  }, [client, status, error, stale, saved, removal, notice, load, finishRemoval]);

  return <LibraryContext value={value}>{children}</LibraryContext>;
}
