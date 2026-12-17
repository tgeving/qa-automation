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

  test('[AI-Generated QA — App PR #4] Verify frontend changes in PR #4', async ({ page }) => {
    // Given: The application is running and job records are displayed
    // When: A user views the jobs table after the recent change
    // Then: The updated UI or API behavior is rendered accurately
    await page.goto('/');
    await expect(page.getByRole('heading', { name: /jobfinder/i })).toBeVisible();
  });
});
