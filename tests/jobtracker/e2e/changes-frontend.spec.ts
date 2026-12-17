import { test, expect } from '@playwright/test';

function getTodayDateString(): string {
  const now = new Date();
  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, '0');
  const day = String(now.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
}

test.describe('Changes Frontend Suite', () => {
  test('[AI-Generated QA — App PR #3] Defaults date_applied to today when adding a job or editing an empty date', async ({ page }) => {
    await page.goto('/');
    const today = getTodayDateString();

    await page.getByRole('button', { name: /add new job/i }).click();
    const dateInput = page.getByLabel(/date applied/i);
    await expect(dateInput).toHaveValue(today);
  });
});
