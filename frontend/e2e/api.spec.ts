import { expect, test } from '@playwright/test';
import { check } from './axe';

// The API is stubbed in the browser: these cover what the interface does, not the backend.
const cors = { 'access-control-allow-origin': '*', 'access-control-allow-headers': '*', 'access-control-allow-methods': '*' };
const entry = {
  id: 'e1', user_id: 's', book_ref_id: '978', pages_read: 120, status: 'Reading', notes: [], added_at: '2026-01-01T00:00:00', last_updated: '2026-01-01T00:00:00',
  book_metadata: { isbn: '978', title: 'Dune', author: 'Frank Herbert', total_pages: 412, cover_image_url: null },
};

test('a dead server is explained, and the shelf appears once it is back', async ({ page }) => {
  let up = false;
  await page.route('http://api.test/**', (route) => {
    if (!up) return route.abort();
    const url = route.request().url();
    const json = url.includes('/session') ? { session_id: 's' } : url.includes('/dashboard') ? { books: [entry] } : { engine: 'local', recommendations: [
      { id: '2', title: 'Hyperion', author: 'Dan Simmons', total_pages: 482, categories: ['Science Fiction'], why: 'Shares religion and empire with Dune, on your shelf.', because_of: [{ book_id: 'e1', title: 'Dune' }], shared_themes: ['pilgrimage'] },
    ] };
    return route.fulfill({ json, headers: cors });
  });
  await page.goto('/');
  await expect(page.getByRole('alert')).toContainText('The BookVe server can’t be reached.');
  await check(page);
  up = true;
  await page.getByRole('button', { name: 'Try again' }).click();
  await expect(page.getByRole('link', { name: /^Dune by Frank Herbert. Page 120 of 412/ })).toBeVisible();
  await expect(page.locator('.why').getByRole('link', { name: 'Dune' })).toBeVisible();
  await expect(page.getByText(/^Because/)).toHaveCount(0);
  await page.getByRole('link', { name: 'Suggestions', exact: true }).click();
  await expect(page.getByText('Shared themes: pilgrimage.')).toBeVisible();
  await page.getByRole('link', { name: 'Shelf', exact: true }).click();

  up = false;
  await page.reload();
  await expect(page.getByText(/This is your shelf as it was last time/)).toBeVisible();
  await expect(page.getByRole('link', { name: /^Dune by/ })).toBeVisible();
  await check(page);
});
