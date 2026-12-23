import type { Book } from '../client/types';

/** Stable small hash, so a book always gets the same binding. */
export function hash(text: string): number {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 16777619);
  return h >>> 0;
}

export type Face = 'clarendon' | 'grotesk' | 'condensed';
export type Trim = 'plain' | 'rules' | 'bands';
export interface Binding {
  face: Face;
  trim: Trim;
  layout: 'title' | 'band' | 'initial';
  /** Share of the shelf height. Books differ in height; this carries no data. */
  height: number;
}

export function bindingFor(book: Pick<Book, 'title' | 'author'>): Binding {
  const h = hash(`${book.title}/${book.author}`);
  return {
    face: (['clarendon', 'condensed', 'grotesk'] as const)[h % 3] ?? 'clarendon',
    trim: (['plain', 'rules', 'bands'] as const)[(h >>> 4) % 3] ?? 'plain',
    layout: (['title', 'band', 'initial'] as const)[(h >>> 8) % 3] ?? 'title',
    height: 0.88 + ((h >>> 12) % 5) * 0.03,
  };
}

/** Average letter width in em, measured from the bundled fonts at the weights used. */
export const LETTER: Record<Face, number> = { clarendon: 0.62, grotesk: 0.57, condensed: 0.42 };

export const MIN_SPINE = 30;
export const MAX_SPINE = 150;

/** Thickness is pages times a fixed scale, held to a range that can still be read and tapped. */
export function spineWidth(pages: number | null, pxPerPage: number): number {
  if (!pages) return MIN_SPINE;
  return Math.round(Math.min(MAX_SPINE, Math.max(MIN_SPINE, pages * pxPerPage)));
}

export const shortTitle = (title: string) => (title.length > 26 ? (title.split(/:\s|\s\(/)[0] ?? title) : title);

export function surname(author: string): string {
  const first = author.split(/,\s| & | and /)[0]?.trim() ?? author;
  const words = first.split(/\s+/);
  const last = words.at(-1) ?? first;
  const particle = words.at(-2);
  return particle && /^(le|la|de|di|da|von|van|st\.?|del|mc)$/i.test(particle) ? `${particle} ${last}` : last;
}

/** Largest type size and line count that fits a title into a box `length` long and `depth` deep. */
export function fitTitle(title: string, face: Face, length: number, depth: number, max = 30): { size: number; lines: number } {
  const letter = LETTER[face];
  const longest = Math.max(...title.split(/\s+/).map((w) => w.length));
  let best = { size: 0, lines: 1 };
  for (let lines = 1; lines <= 3; lines++) {
    // Broken lines never fill evenly, so allow for a ragged edge.
    const perLine = lines === 1 ? title.length : Math.max(longest, (title.length / lines) * 1.25);
    const size = Math.min(max, depth / (lines * 1.12), length / (perLine * letter));
    if (size > best.size * 1.08) best = { size, lines };
  }
  return { size: Math.max(11, Math.floor(best.size * 2) / 2), lines: best.lines };
}
