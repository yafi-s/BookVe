import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from './App';
import { createDemoClient } from './client/demoClient';
import { UNDO_MS } from './client/library';
import { ClientError, type BookveClient } from './client/types';
import { aBook, anEntry } from './lib/testing';

// jsdom has no layout, media queries or modal dialogs.
beforeEach(() => {
  localStorage.clear();
  window.location.hash = '';
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} });
  vi.stubGlobal('scrollTo', () => {});
  window.matchMedia = (query) => ({ matches: false, media: query, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList;
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; };
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const shelfOf = (...entries: ReturnType<typeof anEntry>[]) => localStorage.setItem('bookve_demo_shelf_v1', JSON.stringify(entries));
const start = (over: Partial<BookveClient> = {}) => {
  const client = { ...createDemoClient(), ...over };
  render(<App client={client} />);
  return client;
};

describe('first run', () => {
  it('goes from picked books to explained suggestions', async () => {
    const user = userEvent.setup();
    start();
    await user.click(await screen.findByRole('button', { name: 'Dune by Frank Herbert' }));
    await user.click(screen.getByRole('button', { name: 'See what to read next' }));
    expect(await screen.findByRole('heading', { level: 1, name: /1.book on your shelf, finished/ })).toBeTruthy();
    const next = screen.getByRole('region', { name: 'What to read next' });
    expect((await within(next).findAllByText(/Because/)).length).toBe(3);
    expect(within(next).getAllByRole('link', { name: 'Dune' }).length).toBe(3);
  });
});

describe('removing a book', () => {
  const remove = async () => {
    fireEvent.click(await screen.findByRole('link', { name: /^Dune by/ }));
    fireEvent.click(await screen.findByRole('button', { name: 'Remove from shelf' }));
  };
  const books = () => [anEntry(), anEntry({ id: 'entry-2', book: aBook({ id: 'emma', title: 'Emma', author: 'Jane Austen' }) })];

  it('asks the server only once the undo time is over', async () => {
    shelfOf(...books());
    const client = start({ remove: vi.fn(createDemoClient().remove) });
    await screen.findByRole('link', { name: /^Dune by/ });
    vi.useFakeTimers({ shouldAdvanceTime: true });
    await remove();
    expect(screen.queryByRole('link', { name: /^Dune by/ })).toBeNull();
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Undo' }));
    expect(client.remove).not.toHaveBeenCalled();
    await act(() => vi.advanceTimersByTimeAsync(UNDO_MS + 50));
    expect(client.remove).toHaveBeenCalledWith('entry-1', false);
  });

  it('brings the book back with its notes', async () => {
    const [dune, emma] = books();
    shelfOf({ ...dune!, notes: [{ id: 'n', text: 'Keep me', createdAt: '2026-01-01' }] }, emma!);
    start();
    await remove();
    fireEvent.click(screen.getByRole('button', { name: 'Undo' }));
    fireEvent.click(await screen.findByRole('link', { name: /^Dune by/ }));
    expect(await screen.findByText('Keep me')).toBeTruthy();
  });

  it('puts the book back and says so when the server refuses', async () => {
    shelfOf(...books());
    start({ remove: () => Promise.reject(new ClientError('unreachable', 'The BookVe server can’t be reached.')) });
    await screen.findByRole('link', { name: /^Dune by/ });
    vi.useFakeTimers({ shouldAdvanceTime: true });
    await remove();
    await act(() => vi.advanceTimersByTimeAsync(UNDO_MS + 50));
    expect(screen.getByText(/Dune is back on your shelf because it couldn’t be removed/)).toBeTruthy();
    expect(screen.getByRole('link', { name: /^Dune by/ })).toBeTruthy();
  });
});

describe('progress', () => {
  it('returns to the saved page and explains when a save fails', async () => {
    shelfOf(anEntry({ status: 'Reading', pagesRead: 50 }));
    start({ update: () => Promise.reject(new ClientError('offline', 'You’re offline.')) });
    fireEvent.click(await screen.findByRole('link', { name: /^Dune by/ }));
    const page = await screen.findByRole<HTMLInputElement>('textbox', { name: 'I’m on page' });
    fireEvent.change(page, { target: { value: '120' } });
    fireEvent.blur(page);
    expect(page.value).toBe('120');
    expect(await screen.findByText(/Not saved.*You’re offline/)).toBeTruthy();
    expect(page.value).toBe('50');
  });
});

describe('when the server is down', () => {
  const down = () => Promise.reject(new ClientError('unreachable', 'The BookVe server can’t be reached.'));

  it('says so and recovers on retry', async () => {
    let up = false;
    start({ mode: 'api', getShelf: () => (up ? Promise.resolve([anEntry()]) : down()) });
    expect((await screen.findByRole('alert')).textContent).toContain('Your shelf didn’t load. The BookVe server can’t be reached.');
    up = true;
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByRole('link', { name: /^Dune by/ })).toBeTruthy();
  });

  it('shows the shelf from the last visit', async () => {
    localStorage.setItem('bookve_last_shelf', JSON.stringify([anEntry()]));
    start({ mode: 'api', getShelf: down });
    expect(await screen.findByRole('link', { name: /^Dune by/ })).toBeTruthy();
    expect(screen.getByText(/This is your shelf as it was last time/)).toBeTruthy();
  });

  it('keeps the shelf usable when only suggestions fail', async () => {
    shelfOf(anEntry());
    start({ recommend: down });
    expect((await screen.findByRole('alert')).textContent).toContain('Suggestions didn’t load.');
    expect(screen.getByRole('link', { name: /^Dune by/ })).toBeTruthy();
  });
});

describe('search suggestions', () => {
  it('are driven by the keyboard', async () => {
    const user = userEvent.setup();
    window.location.hash = '#/search';
    start();
    const box = await screen.findByRole('combobox', { name: 'Title, author or ISBN' });
    await user.type(box, 'le guin');
    const options = await screen.findAllByRole('option');
    expect(options.length).toBe(2);
    await user.keyboard('{ArrowDown}{ArrowDown}');
    expect(box.getAttribute('aria-activedescendant')).toBe(options[1]?.id);
    await user.keyboard('{ArrowDown}');
    expect(box.getAttribute('aria-activedescendant')).toBeNull();
    await user.keyboard('{ArrowDown}{Enter}');
    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: /^Reading it/ }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(screen.getByText(/is on your shelf\.$/)).toBeTruthy();
  });
});
