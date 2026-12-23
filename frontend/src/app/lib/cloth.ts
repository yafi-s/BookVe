import type { Book } from '../client/types';

/** Book-cloth colours. One per subject, so colour on the shelf means something. */
export interface Cloth {
  name: string;
  match: RegExp;
  /** Light theme: read part is dark cloth with pale lettering. */
  light: string;
  /** Dark theme: read part is bright cloth with dark lettering. */
  dark: string;
}

// First match wins, so narrow subjects come before broad ones.
export const CLOTHS: Cloth[] = [
  { name: 'Science fiction', match: /science fiction|sci-?fi|dystopia|cyberpunk|space/i, light: '#1f4aa3', dark: '#83a4e6' },
  { name: 'Fantasy', match: /fantasy|magic|fairy|myth|isekai|supernatural/i, light: '#6a2c78', dark: '#c391ce' },
  { name: 'Crime and thrillers', match: /myster|thriller|crime|detective|suspense|horror/i, light: '#2b2d38', dark: '#a9afbf' },
  { name: 'Romance', match: /romance|love stor/i, light: '#a82a62', dark: '#df8cae' },
  { name: 'Science and nature', match: /science|nature|biolog|physic|mathem|medic|ecolog|computer|technolog/i, light: '#0c6657', dark: '#66b9a3' },
  { name: 'History and biography', match: /history|biograph|memoir|autobiograph|historical/i, light: '#7d5200', dark: '#cfa456' },
  { name: 'Ideas', match: /philosoph|psycholog|religio|politic|econom|business|self-help|social|essay/i, light: '#a83e12', dark: '#e2946e' },
  { name: 'Fiction', match: /(?<!non-?)fiction|classic|contemporary|children|young adult|juvenile|graphic|comic|manga|humou?r|literary|literature|novel|poet|drama|short stor/i, light: '#9b1c31', dark: '#e08790' },
];
export const PLAIN: Cloth = { name: 'Other', match: /$^/, light: '#46565f', dark: '#a0afb8' };

export function clothFor(book: Pick<Book, 'categories'>): Cloth {
  const found = book.categories.map((category) => CLOTHS.find((c) => c.match.test(category))).filter((c) => c !== undefined);
  // "Fiction" is true of half the shelf, so anything more particular beats it.
  return found.find((c) => c.name !== 'Fiction') ?? found[0] ?? PLAIN;
}

const toRgb = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16)) as [number, number, number];
const toHex = (rgb: number[]) => '#' + rgb.map((v) => Math.round(v).toString(16).padStart(2, '0')).join('');

export function mix(a: string, b: string, shareOfA: number): string {
  const [x, y] = [toRgb(a), toRgb(b)];
  return toHex(x.map((v, i) => v * shareOfA + (y[i] ?? 0) * (1 - shareOfA)));
}

export function contrast(a: string, b: string): number {
  const lum = (hex: string) => {
    const [r, g, b2] = toRgb(hex).map((v) => {
      const s = v / 255;
      return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
    }) as [number, number, number];
    return 0.2126 * r + 0.7152 * g + 0.0722 * b2;
  };
  const [hi, lo] = [lum(a), lum(b)].sort((p, q) => q - p) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
}

export interface Ink {
  read: string;
  onRead: string;
  unread: string;
  onUnread: string;
}

export function inkFor(cloth: Cloth, theme: 'light' | 'dark'): Ink {
  return theme === 'light'
    ? { read: cloth.light, onRead: '#ffffff', unread: mix(cloth.light, '#ffffff', 0.13), onUnread: mix(cloth.light, '#000000', 0.8) }
    : { read: cloth.dark, onRead: '#12231d', unread: mix(cloth.dark, '#12231d', 0.24), onUnread: mix(cloth.dark, '#ffffff', 0.62) };
}

/** Both themes as CSS variables, so switching theme needs no re-render. */
export function clothVars(book: Pick<Book, 'categories'>): Record<string, string> {
  const cloth = clothFor(book);
  const vars: Record<string, string> = {};
  for (const theme of ['light', 'dark'] as const) {
    const ink = inkFor(cloth, theme);
    vars[`--${theme}-read`] = ink.read;
    vars[`--${theme}-on-read`] = ink.onRead;
    vars[`--${theme}-unread`] = ink.unread;
    vars[`--${theme}-on-unread`] = ink.onUnread;
  }
  return vars;
}
