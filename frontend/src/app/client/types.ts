export type Status = 'To Read' | 'Reading' | 'Completed';

export type Kind = 'book' | 'manga' | 'manhwa' | 'manhua' | 'light novel';
/** What to suggest: whatever the shelf holds, or one side only. */
export type Medium = 'all' | 'books' | 'comics';

export interface Book {
  /** ISBN, or a provider ID such as `google_abc` or `mal_123`. The backend calls this `isbn`. */
  id: string;
  title: string;
  author: string;
  /** Missing on shelves saved before BookVe had series: a book. */
  kind?: Kind;
  /** Pages, or chapters for a series. null when no source knows the length. */
  pages: number | null;
  year: number | null;
  categories: string[];
  cover: string | null;
  description: string | null;
}

export interface Note {
  id: string;
  text: string;
  createdAt: string;
}

export interface ShelfBook {
  /** The shelf entry's own ID, different from `book.id`. */
  id: string;
  book: Book;
  pagesRead: number;
  status: Status;
  notes: Note[];
  addedAt: string;
  updatedAt: string;
}

export interface ShelfPatch {
  pagesRead?: number;
  status?: Status;
}

export type Engine = 'learned' | 'local' | 'lexical' | 'llm' | 'placeholder';

export interface Recommendation {
  book: Book;
  why: string;
  /** `id` may be a shelf entry ID or a book ID, so match with `findCause`. */
  becauseOf: { id: string; title: string }[];
  sharedThemes: string[];
  /** Percent of readers who loved the first cause and also this. Demo only: the API says it in `why`. */
  share?: number;
}

export interface Recommendations {
  engine: Engine;
  items: Recommendation[];
}

/** Everything the interface needs. `apiClient` talks to FastAPI, `demoClient` to localStorage. */
export interface BookveClient {
  readonly mode: 'api' | 'demo';
  getShelf(): Promise<ShelfBook[]>;
  suggest(query: string, signal?: AbortSignal): Promise<Book[]>;
  search(query: string, signal?: AbortSignal): Promise<Book[]>;
  /** Well-known books to choose from on an empty shelf. */
  starters(): Promise<Book[]>;
  add(book: Book, status: Status): Promise<ShelfBook>;
  update(entry: ShelfBook, patch: ShelfPatch): Promise<ShelfBook>;
  /** `leaving` is set when the page is closing and the request must outlive it. */
  remove(entryId: string, leaving?: boolean): Promise<void>;
  addNote(entryId: string, text: string): Promise<Note>;
  removeNote(entryId: string, noteId: string): Promise<void>;
  recommend(limit: number, medium: Medium, signal?: AbortSignal): Promise<Recommendations>;
  /** Demo only: a half-read shelf for people who just want to look around. */
  loadSample?(): Promise<ShelfBook[]>;
}

export type FailureKind = 'offline' | 'unreachable' | 'timeout' | 'server' | 'rejected' | 'storage';

export class ClientError extends Error {
  readonly kind: FailureKind;
  constructor(kind: FailureKind, message: string) {
    super(message);
    this.name = 'ClientError';
    this.kind = kind;
  }
}
