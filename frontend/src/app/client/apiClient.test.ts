import { beforeEach, describe, expect, it, vi } from 'vitest';
import { anEntry } from '../lib/testing';
import { createApiClient } from './apiClient';

const wire = (over = {}) => ({
  id: 'e1', user_id: 'u', book_ref_id: '978', pages_read: 10, status: 'Reading', notes: [], added_at: '2026-01-01', last_updated: '2026-01-02',
  book_metadata: { isbn: '978', title: 'Dune', author: 'Frank Herbert', total_pages: 412, cover_image_url: 'http://books.google.com/x.jpg' }, ...over,
});
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const fetchMock = vi.fn<typeof fetch>();
const client = createApiClient('http://api.test/');
const requests = () => fetchMock.mock.calls.map(([url, init]) => `${init?.method ?? 'GET'} ${String(url).replace('http://api.test/api/v1', '')}`);

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
  localStorage.clear();
});

describe('API client', () => {
  it('creates one session for calls that start together, then reuses it', async () => {
    fetchMock.mockImplementation(async (url) => (String(url).includes('session') ? json({ session_id: 's1' }) : json({ books: [wire()] })));
    await Promise.all([client.getShelf(), client.getShelf()]);
    await client.getShelf();
    expect(requests().filter((r) => r.includes('session'))).toEqual(['POST /session/']);
    expect(fetchMock.mock.lastCall?.[1]?.headers).toMatchObject({ 'X-Session-ID': 's1' });
  });

  it('accepts metadata without the newer fields and upgrades cover links to https', async () => {
    localStorage.setItem('bookve_session_id', 's');
    fetchMock.mockResolvedValue(json({ books: [wire()] }));
    const [entry] = await client.getShelf();
    expect(entry?.book).toMatchObject({ pages: 412, year: null, categories: [], cover: 'https://books.google.com/x.jpg' });
  });

  it('sends the status again when an older backend derives a different one', async () => {
    localStorage.setItem('bookve_session_id', 's');
    fetchMock.mockResolvedValueOnce(json(wire({ status: 'To Read', pages_read: 0 }))).mockResolvedValueOnce(json(wire({ pages_read: 0 })));
    const saved = await client.update(anEntry({ id: 'e1', status: 'To Read' }), { status: 'Reading' });
    expect(saved.status).toBe('Reading');
    expect(fetchMock.mock.lastCall?.[1]?.body).toBe('{"status":"Reading"}');
  });

  it('reads the recommendations contract', async () => {
    localStorage.setItem('bookve_session_id', 's');
    fetchMock.mockResolvedValue(json({
      engine: 'local',
      recommendations: [{ id: '1', title: 'Hyperion', author: 'Dan Simmons', total_pages: 482, published_year: 1989, categories: ['SF'], cover_image_url: null, description: null, why: 'w', because_of: [{ book_id: 'e1', title: 'Dune' }], shared_themes: ['empire'] }],
    }));
    const { engine, items } = await client.recommend(6, 'all');
    expect(requests()).toEqual(['GET /recommendations/?limit=6&kind=all']);
    expect(engine).toBe('local');
    expect(items[0]).toMatchObject({ book: { title: 'Hyperion', year: 1989 }, becauseOf: [{ id: 'e1', title: 'Dune' }], sharedThemes: ['empire'] });
  });

  it('tells apart a dead server, a server error and a refusal', async () => {
    localStorage.setItem('bookve_session_id', 's');
    fetchMock.mockRejectedValueOnce(new TypeError('Failed to fetch'));
    await expect(client.getShelf()).rejects.toMatchObject({ kind: 'unreachable' });
    fetchMock.mockResolvedValueOnce(json({ detail: 'boom' }, 500));
    await expect(client.getShelf()).rejects.toMatchObject({ kind: 'server' });
    fetchMock.mockResolvedValueOnce(json({ detail: 'Book already in your library' }, 400));
    await expect(client.getShelf()).rejects.toMatchObject({ kind: 'rejected', message: 'Book already in your library' });
  });
});
