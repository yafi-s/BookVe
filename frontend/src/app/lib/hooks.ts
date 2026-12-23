import { useEffect, useRef, useState, useSyncExternalStore } from 'react';

export function useMediaQuery(query: string): boolean {
  return useSyncExternalStore(
    (notify) => {
      const list = window.matchMedia(query);
      list.addEventListener('change', notify);
      return () => list.removeEventListener('change', notify);
    },
    () => window.matchMedia(query).matches,
  );
}

export function useOnline(): boolean {
  return useSyncExternalStore(
    (notify) => {
      window.addEventListener('online', notify);
      window.addEventListener('offline', notify);
      return () => {
        window.removeEventListener('online', notify);
        window.removeEventListener('offline', notify);
      };
    },
    () => navigator.onLine,
  );
}

/** Shelf size for this screen. `pxPerPage` is what makes thickness a true scale. */
export function useShelfScale(): { height: number; pxPerPage: number } {
  const wide = useMediaQuery('(min-width: 1100px)');
  const medium = useMediaQuery('(min-width: 640px)');
  return wide ? { height: 312, pxPerPage: 0.13 } : medium ? { height: 270, pxPerPage: 0.115 } : { height: 224, pxPerPage: 0.1 };
}

export type Load<T> = { state: 'loading' } | { state: 'error'; error: unknown } | { state: 'ready'; data: T };

/** Runs `load` when `key` changes and drops answers that arrive out of order. A null key does nothing. */
export function useLoad<T>(key: string | null, load: (signal: AbortSignal) => Promise<T>) {
  const [result, setResult] = useState<{ key: string; load: Load<T> } | null>(null);
  const [attempt, setAttempt] = useState(0);
  const latest = useRef(load);
  useEffect(() => {
    latest.current = load;
  });
  useEffect(() => {
    if (key === null) return;
    const controller = new AbortController();
    latest.current(controller.signal).then(
      (data) => !controller.signal.aborted && setResult({ key, load: { state: 'ready', data } }),
      (error: unknown) => !controller.signal.aborted && setResult({ key, load: { state: 'error', error } }),
    );
    return () => controller.abort();
  }, [key, attempt]);

  const current: Load<T> = result && result.key === key ? result.load : { state: 'loading' };
  const retry = () => {
    setResult(null);
    setAttempt((n) => n + 1);
  };
  /** The last good answer, kept on screen while a new one loads. */
  const previous = result?.load.state === 'ready' ? result.load.data : null;
  return { current, previous, retry };
}

export function useTitle(title: string) {
  useEffect(() => {
    document.title = title === 'BookVe' ? title : `${title} | BookVe`;
  }, [title]);
}
