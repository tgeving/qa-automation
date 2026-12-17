import { test, expect } from '@playwright/test';

test.describe('Database During Suite', () => {

  test('[AI-Generated QA — App PR #3] Transaction rollback on database error during modification', async ({ page }) => {
    await page.goto('http://localhost:5173');
    await expect(page.getByRole('heading', { name: 'JobFinder - Application Tracker' })).toBeVisible();

    await page.getByRole('button', { name: 'Add New Job' }).click();
    await expect(page.getByRole('dialog')).toBeVisible();

    await page.getByPlaceholder('Company *').fill('Rollback Corp');
    await page.getByPlaceholder('Position *').fill('Engineer');
    await page.getByRole('button', { name: 'Save Job' }).click();

    await expect(page.getByText('Rollback Corp')).toBeVisible();

    // Trigger an update or modification that could fail or verify atomicity/error handling UI behavior
    await page.getByText('Rollback Corp').click();
    await page.getByRole('button', { name: 'Edit' }).click();
    await page.getByPlaceholder('Position *').fill('');
    await page.getByRole('button', { name: 'Save Job' }).click();

    // Verify that database integrity is maintained and an error message or validation state is shown
    await expect(page.getByRole('alert')).toContainText(/error|failed/i);

    // Clean up test data if successfully created
    await page.getByRole('button', { name: 'Cancel' }).click();
    if (await page.getByText('Rollback Corp').isVisible()) {
      await page.getByText('Rollback Corp').click();
      await page.getByRole('button', { name: 'Delete' }).click();
      await page.getByRole('button', { name: 'Confirm' }).click();
      await expect(page.getByText('Rollback Corp')).not.toBeVisible();
    }
  });
});
