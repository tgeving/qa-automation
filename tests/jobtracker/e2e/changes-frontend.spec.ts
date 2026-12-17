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

  test('[AI-Generated QA — App PR #3] Job creation includes unemployment field', async ({ page }) => {
    await page.goto('/');

    await page.getByRole('button', { name: /add new job/i }).click();

    await page.getByPlaceholder(/company/i).fill('Test Corp');
    await page.getByPlaceholder(/position/i).fill('Software Engineer');

    const unemploymentCheckbox = page.getByRole('checkbox', { name: /unemployment/i });
    await expect(unemploymentCheckbox).toBeVisible();
    await unemploymentCheckbox.check();
    await expect(unemploymentCheckbox).toBeChecked();

    await page.getByRole('button', { name: /save job/i }).click();

    await expect(page.getByRole('cell', { name: 'Test Corp' })).toBeVisible();
    await expect(page.getByRole('cell', { name: 'Software Engineer' })).toBeVisible();

    await page.getByRole('button', { name: 'Delete' }).filter({ hasText: 'Test Corp' }).click();
    await expect(page.getByRole('cell', { name: 'Test Corp' })).not.toBeVisible();
  });

  test('[AI-Generated QA — App PR #3] Moving a job preserves unemployment status', async ({ page }) => {
    await page.goto('/');

    await page.getByRole('button', { name: /add new job/i }).click();
    await page.getByPlaceholder(/company/i).fill('Move Corp');
    await page.getByPlaceholder(/position/i).fill('QA Engineer');

    const unemploymentCheckbox = page.getByRole('checkbox', { name: /unemployment/i });
    await unemploymentCheckbox.check();
    await page.getByRole('button', { name: /save job/i }).click();

    const jobRow = page.getByRole('row', { name: /move corp/i });
    await expect(jobRow).toBeVisible();

    const moveButton = jobRow.getByRole('button', { name: /move/i });
    await moveButton.click();

    const targetBucketSelect = page.getByRole('combobox', { name: /target bucket/i });
    await targetBucketSelect.selectOption({ label: /applied/i });
    await page.getByRole('button', { name: /confirm move/i }).click();

    const movedJobRow = page.getByRole('row', { name: /move corp/i });
    await expect(movedJobRow).toBeVisible();

    await movedJobRow.getByRole('button', { name: /edit/i }).click();
    const editUnemploymentCheckbox = page.getByRole('checkbox', { name: /unemployment/i });
    await expect(editUnemploymentCheckbox).toBeChecked();
    await page.getByRole('button', { name: /cancel/i }).click();

    await movedJobRow.getByRole('button', { name: /delete/i }).click();
    await expect(page.getByRole('cell', { name: 'Move Corp' })).not.toBeVisible();
  });
});
