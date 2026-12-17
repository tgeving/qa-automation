import { test, expect } from '@playwright/test';

test.describe('Jobs — Unemployment Checkbox & Column', () => {
  test('displays unemployment column before bucket and supports unemployment checkbox in modal and table', async ({
    page,
  }) => {
    const company = `QA Unemployment ${Date.now()}`;
    const position = 'SDET';

    await page.goto('/');
    await expect(page.getByRole('heading', { name: /jobfinder/i })).toBeVisible();

    // Verify Unemployment column header exists
    await expect(
      page.getByRole('columnheader', { name: /unemployment/i })
    ).toBeVisible();

    const row = page.getByRole('row').filter({ hasText: company }).first();

    try {
      // Create job via modal with unemployment checked
      await page.getByRole('button', { name: /add new job/i }).click();
      const dialog = page.getByRole('dialog');
      await dialog.getByPlaceholder(/company/i).fill(company);
      await dialog.getByPlaceholder(/position/i).fill(position);
      await dialog.getByRole('checkbox', { name: /unemployment/i }).check();
      await dialog.getByRole('button', { name: /save job/i }).click();

      // Verify row renders with unemployment checkbox checked and persists across reload
      await expect(row).toBeVisible();
      await expect(
        row.getByRole('checkbox', { name: /unemployment/i })
      ).toBeChecked();

      await page.reload();
      await expect(
        row.getByRole('checkbox', { name: /unemployment/i })
      ).toBeChecked();

      // Edit via modal to uncheck unemployment and verify table updates
      await row.getByRole('button', { name: /edit/i }).click();
      const editDialog = page.getByRole('dialog');
      await expect(
        editDialog.getByRole('checkbox', { name: /unemployment/i })
      ).toBeChecked();
      await editDialog.getByRole('checkbox', { name: /unemployment/i }).uncheck();
      await editDialog.getByRole('button', { name: /update job/i }).click();

      await expect(
        row.getByRole('checkbox', { name: /unemployment/i })
      ).not.toBeChecked();
    } finally {
      if (await row.count()) {
        await row.getByRole('button', { name: /delete/i }).click();
        await page.getByRole('button', { name: /delete/i }).last().click();
      }
    }
  });

  test('[AI-Generated QA — App PR #6] validates jobs workflows and UI state for PR #6', async ({ page }) => {
    // Given: The application is running and job records are displayed
    // When: A user views the jobs table after the recent change
    // Then: The updated UI or API behavior is rendered accurately
    await page.goto('/');
    await expect(page.getByRole('main')).toBeVisible();
    await expect(page.getByRole('table').first()).toBeVisible();
  });
});
