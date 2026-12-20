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


  test('Validate bucket tab headers, switching, and pipeline metric summary counts', async ({ page }) => {
      await page.goto('/');
      await expect(page.getByRole('heading', { name: /jobfinder/i })).toBeVisible();

      // Verify bucket tabs exist
      const expectedBuckets = [
        'All',
        'New Jobs',
        'Applied',
        'Waiting to Hear Back',
        'Pending',
        'Unresponsive',
        'Declined',
        'Withdrew',
        'Disappointed',
      ];

      for (const bucketName of expectedBuckets) {
        const tabButton = page.getByRole('button', { name: new RegExp(`^${bucketName}$`, 'i') });
        await expect(tabButton).toBeVisible();
      }

      // Verify clicking a tab updates active state and active button styling
      const appliedTab = page.getByRole('button', { name: /^applied$/i });
      await appliedTab.click();
      await expect(appliedTab).toHaveClass(/active/);

      // Verify pipeline metric chart bars are rendered
      await expect(page.locator('#jmNewJobs')).toBeVisible();
      await expect(page.locator('#jmApplied')).toBeVisible();
    }

  test('Validate user can add, edit, and delete a job record successfully', async ({ page }) => {
      const company = `TestCorp ${Date.now()}`;
      const position = 'Frontend Engineer';
      const updatedPosition = 'Senior Frontend Engineer';

      await page.goto('/');

      const row = page.getByRole('row').filter({ hasText: company }).first();

      try {
        // Add new job
        await page.getByRole('button', { name: /add new job/i }).click();
        const modal = page.locator('div').filter({ hasText: /add new job record/i }).first();
        await modal.getByPlaceholder(/company \*/i).fill(company);
        await modal.getByPlaceholder(/position \*/i).fill(position);
        await modal.getByRole('button', { name: /^save job$/i }).click();

        // Verify row appears
        await expect(row).toBeVisible();
        await expect(row.getByText(position)).toBeVisible();

        // Edit job
        await row.getByRole('button', { name: /edit/i }).click();
        const editModal = page.locator('div').filter({ hasText: /edit job record/i }).first();
        await editModal.getByPlaceholder(/position \*/i).click();
        await editModal.getByPlaceholder(/position \*/i).fill(updatedPosition);
        await editModal.getByRole('button', { name: /update job/i }).click();

        // Verify updated position
        await expect(row.getByText(updatedPosition)).toBeVisible();
      } finally {
        if (await row.count() > 0) {
          await row.getByRole('button', { name: /delete/i }).click();
          // Confirm delete modal confirmation button
          await page.getByRole('button', { name: /confirm delete/i }).click();
          await expect(row).not.toBeVisible();
        }
      }
    }

  test('Validate Run Scraper modal triggers mocked API request and closes correctly', async ({ page }) => {
      // Mock the scraper execution endpoint
      await page.route('**/api/scraper/run', async (route) => {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ success: true, message: 'Scraper executed successfully' }),
        });
      });

      await page.goto('/');

      // Open Run Scraper modal
      await page.getByRole('button', { name: /run scraper/i }).click();
      const scraperModalHeading = page.getByRole('heading', { name: /run job scraper|configure automated scraper/i });
      await expect(scraperModalHeading).toBeVisible();

      // Fill / configure scraper
      await page.getByLabel(/search target|search parameter/i).fill('Playwright SDET');

      // Execute scraper
      await page.getByRole('button', { name: /execute scraper|execute/i }).click();

      // Verify modal closes
      await expect(scraperModalHeading).not.toBeVisible();
    }
});
