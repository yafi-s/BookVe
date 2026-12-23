import { expect, test } from '@playwright/test';
import { check } from './axe';

// Covers come from Open Library; the tests must not depend on it.
test.beforeEach(({ page }) => page.route('https://covers.openlibrary.org/**', (route) => route.abort()));

test('first visit to a reasoned suggestion, then a page saved across a reload', async ({ page }) => {
  await page.goto('/');
  for (const title of ['Dune', 'The Night Circus', 'Beloved']) await page.getByRole('button', { name: `${title} by` }).click();
  await page.getByRole('button', { name: 'See what to read next' }).click();
  const next = page.getByRole('region', { name: 'What to read next' });
  await expect(next.getByText(/^Because you finished/)).toHaveCount(6);

  await next.getByRole('button', { name: /^Want to read/ }).first().click();
  await expect(page.getByRole('heading', { level: 2, name: '4 books on your shelf' })).toBeVisible();

  await page.getByRole('link', { name: /Not started/ }).click();
  await page.getByRole('textbox', { name: 'I’m on page' }).fill('60');
  await page.keyboard.press('Enter');
  await page.getByRole('textbox', { name: 'New note' }).fill('Started on the train.');
  await page.getByRole('button', { name: 'Add note' }).click();
  await expect(page.getByRole('dialog').getByText('Started on the train.')).toBeVisible();
  await page.reload();
  await expect(page.getByRole('dialog').getByText('Started on the train.')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByRole('link', { name: /Page 60 of/ })).toBeVisible();
});

test('keyboard only: open, close, remove and undo', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('button', { name: /sample shelf/ }).click();
  const book = page.getByRole('link', { name: /^Wolf Hall by/ });
  await book.focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('dialog', { name: 'Wolf Hall' })).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(book).toBeFocused();

  await page.keyboard.press('Enter');
  await page.getByRole('button', { name: 'Remove from shelf' }).focus();
  await page.keyboard.press('Enter');
  await expect(book).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Undo' })).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(book).toBeVisible();
});

test('leaving during the undo time still removes the book', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('button', { name: /sample shelf/ }).click();
  await page.getByRole('link', { name: /^Anna Karenina by/ }).click();
  await page.getByRole('button', { name: 'Remove from shelf' }).click();
  await page.reload();
  await expect(page.getByRole('heading', { level: 2, name: '11 books on your shelf' })).toBeVisible();
});

for (const width of [360, 820, 1440]) {
  test(`every screen passes axe and fits at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    await page.goto('/');
    await expect(page.getByRole('button', { name: 'Dune by' })).toBeVisible();
    await page.getByRole('button', { name: 'Dune by' }).click();
    await check(page);
    await page.getByRole('button', { name: /sample shelf/ }).click();
    await expect(page.getByText(/^Because/).first()).toBeVisible();
    await check(page);

    await page.getByRole('link', { name: /^Wolf Hall by/ }).click();
    await check(page);
    await page.keyboard.press('Escape');
    await page.getByRole('radio', { name: 'List' }).check();
    await check(page);
    await page.getByRole('link', { name: 'Suggestions', exact: true }).click();
    await expect(page.getByText(/^Because/)).toHaveCount(12);
    await check(page);
    await page.getByRole('link', { name: 'Add a book' }).click();
    await page.getByRole('combobox').fill('le guin');
    await expect(page.getByRole('option')).toHaveCount(2);
    await page.keyboard.press('ArrowDown');
    await check(page);
    await page.keyboard.press('Escape');
    await page.keyboard.press('Enter');
    await expect(page.getByRole('heading', { name: /for “le guin”/ })).toBeVisible();
    await check(page);
  });
}
