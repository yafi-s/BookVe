import { useEffect, useRef, useState } from 'react';
import { Link, Route, Router, Switch, useLocation } from 'wouter';
import { useHashLocation } from 'wouter/use-hash-location';
import { LibraryProvider, UNDO_MS, useLibrary } from './client/library';
import type { BookveClient } from './client/types';
import { useMediaQuery, useOnline } from './lib/hooks';
import { BookDialog } from './screens/BookDialog';
import { FirstRun } from './screens/FirstRun';
import { PicksScreen } from './screens/PicksScreen';
import { SearchScreen } from './screens/SearchScreen';
import { ShelfScreen } from './screens/ShelfScreen';
import { Problem } from './ui/Problem';

export function App({ client }: { client: BookveClient }) {
  // The demo is a static page with no server to rewrite deep links, so it routes in the hash.
  return (
    <Router hook={client.mode === 'demo' ? useHashLocation : undefined}>
      <LibraryProvider client={client}>
        <Layout />
      </LibraryProvider>
    </Router>
  );
}

function Layout() {
  const { client, status, error, stale, reload } = useLibrary();
  const [location] = useLocation();
  const online = useOnline();
  const main = useRef<HTMLElement>(null);
  // Dialog routes sit on top of the shelf, so they do not count as a new screen.
  const screen = location.startsWith('/book/') ? '/' : (`/${location.split('/')[1] ?? ''}`);
  const lastScreen = useRef(screen);

  useEffect(() => {
    if (lastScreen.current === screen) return;
    lastScreen.current = screen;
    window.scrollTo(0, 0);
    if (screen !== '/search') main.current?.querySelector('h1')?.focus();
  }, [screen]);

  return (
    <>
      <a className="skip" href="#main" onClick={(e) => { e.preventDefault(); main.current?.focus(); }}>
        Skip to content
      </a>
      <header className="top">
        <div className="page">
          <Link href="/" className="logo">
            BookVe
          </Link>
          <nav aria-label="Main">
            <NavLink href="/" current={screen === '/'}>Shelf</NavLink>
            <NavLink href="/recommendations" current={screen === '/recommendations'}>Suggestions</NavLink>
            <NavLink href="/search" current={screen === '/search'}>Add a book</NavLink>
          </nav>
          <ThemeButton />
        </div>
      </header>
      {client.mode === 'api' && (!online || stale !== null) && (
        <div className="banner" role="status">
          <p className="page">
            {online ? 'The BookVe server can’t be reached.' : 'You’re offline.'} This is your shelf as it was last time. Changes won’t save until you’re connected.{' '}
            <button type="button" className="link" onClick={() => void reload()}>Try again</button>
          </p>
        </div>
      )}
      <main id="main" ref={main} tabIndex={-1}>
        {status === 'loading' && <Loading />}
        {status === 'error' && <div className="page screen"><Problem what="Your shelf didn’t load." error={error} onRetry={() => void reload()} /></div>}
        {status === 'ready' && (
          <Switch>
            <Route path="/search/:query?">{({ query }) => <SearchScreen key={query} query={query ? decodeURIComponent(query) : ''} />}</Route>
            <Route path="/recommendations"><PicksScreen /></Route>
            <Route path="/book/:id">{({ id }) => <Home openId={id} />}</Route>
            <Route path="/"><Home /></Route>
            <Route><NotFound /></Route>
          </Switch>
        )}
      </main>
      {client.mode === 'demo' && (
        <footer className="page foot muted">
          <p>
            This is a demo with about 500 titles. Your shelf is saved in this browser only. The full app is on{' '}
            <a href="https://github.com/yafi-s/BookVe">GitHub</a>.
          </p>
          <p>
            Book suggestions are derived from <a href="https://github.com/zygmuntz/goodbooks-10k">goodbooks-10k</a>, under{' '}
            <a href="https://creativecommons.org/licenses/by-sa/4.0/">CC BY-SA 4.0</a>. Covers come from <a href="https://openlibrary.org/">Open Library</a>.
          </p>
        </footer>
      )}
      <Toast />
    </>
  );
}

function NavLink({ href, current, children }: { href: string; current: boolean; children: string }) {
  return <Link href={href} aria-current={current ? 'page' : undefined}>{children}</Link>;
}

function Home({ openId }: { openId?: string }) {
  const { shelf } = useLibrary();
  const [, navigate] = useLocation();
  if (!shelf.length) return <FirstRun />;
  const entry = shelf.find((e) => e.id === openId);
  return (
    <>
      <ShelfScreen />
      {entry && <BookDialog key={entry.id} entry={entry} onClose={() => navigate('/')} />}
    </>
  );
}

function NotFound() {
  return (
    <div className="page screen">
      <h1 tabIndex={-1}>There’s no page at this address</h1>
      <p className="lede"><Link href="/">Go to your shelf</Link></p>
    </div>
  );
}

function Loading() {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = window.setTimeout(() => setSlow(true), 4000);
    return () => window.clearTimeout(timer);
  }, []);
  return (
    <div className="page screen" role="status">
      <p className="lede">{slow ? 'Still waiting for the BookVe server. It can be slow to answer the first request.' : 'Getting your shelf'}</p>
    </div>
  );
}

function ThemeButton() {
  const systemDark = useMediaQuery('(prefers-color-scheme: dark)');
  const [chosen, setChosen] = useState(() => document.documentElement.dataset.theme);
  const dark = chosen ? chosen === 'dark' : systemDark;
  return (
    <button
      type="button"
      className="theme"
      aria-label={dark ? 'Use light theme' : 'Use dark theme'}
      onClick={() => {
        const next = dark ? 'light' : 'dark';
        document.documentElement.dataset.theme = next;
        setChosen(next);
        try {
          localStorage.setItem('bookve_theme', next);
        } catch {
          // The theme still applies for this visit.
        }
      }}
    >
      <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
        <circle cx="12" cy="12" r="8.500" fill="none" stroke="currentColor" strokeWidth="1.600" />
        <path d="M12 3.500a8.500 8.500 0 0 1 0 17z" fill="currentColor" />
      </svg>
    </button>
  );
}

function Toast() {
  const { removed, undoRemove, notice, say } = useLibrary();
  const undo = useRef<HTMLButtonElement>(null);
  const removedId = removed?.id;

  // The control that removed the book is gone, so focus goes to the way back.
  useEffect(() => {
    if (!removedId) return;
    undo.current?.focus({ preventScroll: true });
    return () => {
      if (!document.activeElement || document.activeElement === document.body) document.querySelector('h1')?.focus({ preventScroll: true });
    };
  }, [removedId]);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => say(null), UNDO_MS);
    return () => window.clearTimeout(timer);
  }, [notice, say]);

  return (
    <div className="toast-area" role="status">
      {removed ? (
        <p className="toast">
          Removed {removed.book.title}.{' '}
          <button ref={undo} type="button" onClick={undoRemove}>Undo</button>
        </p>
      ) : (
        notice && <p className="toast">{notice}</p>
      )}
    </div>
  );
}
