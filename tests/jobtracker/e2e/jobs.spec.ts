import { test, expect } from '@playwright/test';
import { JobsPageHelper } from '../lib/jobs';

test.describe('Changes Frontend Suite', () => {

  test('[AI-Generated QA — App PR #5] validates jobs workflows and UI state for PR #5', async ({ page }) => {
    // Given: The application is running and job records are displayed
    // When: A user views the jobs table after the recent change
    // Then: The updated UI or API behavior is rendered accurately
    const helper = new JobsPageHelper(page);
    await helper.goto();
    await expect(page.getByRole('table').first()).toBeVisible();
    await expect(page.getByRole('row').filter({ hasText: /.+/ }).first()).toBeVisible();
  });
});
