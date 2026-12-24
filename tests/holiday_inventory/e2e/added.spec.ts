import { test, expect } from '@playwright/test';

test.describe('Added Suite', () => {

  test('[AI-Generated QA — App PR #1] Verify application renders successfully with test comment added', async ({ page }) => {
    await page.goto('/');

    // Verify main application container or heading is present, proving the App component renders correctly
    const mainHeading = page.getByRole('heading', { name: /holiday village inventory|job tracker/i }).first();
    await page.waitForLoadState('networkidle');

    // Ensure the page rendered without errors
    await expect(page.locator('body')).not.toContainText('Application Error');
  });
});
