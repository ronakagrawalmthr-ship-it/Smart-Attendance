import { expect, test } from '@playwright/test';

test('faculty login page renders with no CSP violations', async ({ page }) => {
  const cspViolations: string[] = [];
  page.on('console', (msg) => {
    const text = msg.text();
    if (text.includes('Content Security Policy')) cspViolations.push(text);
  });
  page.on('pageerror', (err) => {
    if (err.message.includes('Content Security Policy')) cspViolations.push(err.message);
  });

  await page.goto('/login');

  await expect(page.getByPlaceholder('Enter your password')).toBeVisible();
  await expect(page.getByRole('button', { name: /Sign In to Faculty Console/i })).toBeVisible();
  expect(cspViolations, cspViolations.join('\n')).toEqual([]);
});
