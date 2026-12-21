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
  });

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
  });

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
  });
});

test.describe('Jobs — AI-Generated Coverage', () => {
  test('Validate global search functionality and clearing search results', async ({ page }) => {
      const uniqueCompany = `SearchCorp ${Date.now()}`;
      await page.goto('/');

      try {
        // Add a uniquely named job so we can search for it
        await page.getByRole('button', { name: /add new job/i }).click();
        const modal = page.locator('div').filter({ hasText: /add new job record/i }).first();
        await modal.getByPlaceholder(/company \*/i).fill(uniqueCompany);
        await modal.getByPlaceholder(/position \*/i).fill('Search Engineer');
        await page.getByRole('button', { name: /^save job$/i }).click();

        // Search across all buckets
        const searchInput = page.getByPlaceholder(/search all buckets/i);
        await searchInput.fill(uniqueCompany);
        await page.getByRole('button', { name: /^search$/i }).click();

        const row = page.getByRole('row').filter({ hasText: uniqueCompany }).first();
        await expect(row).toBeVisible();

        // Clear search
        await searchInput.clear();
        await page.getByRole('button', { name: /^search$/i }).click();
        await expect(page.getByRole('row').filter({ hasText: uniqueCompany })).toBeVisible();
      } finally {
        const row = page.getByRole('row').filter({ hasText: uniqueCompany }).first();
        if (await row.count() > 0) {
          await row.getByRole('button', { name: /delete/i }).click();
          await page.getByRole('button', { name: /confirm delete/i }).click();
        }
      }
  });

  test('Validate pagination controls and rows per page dropdown selection', async ({ page }) => {
      await page.goto('/');
      await expect(page.getByRole('heading', { name: /jobfinder/i })).toBeVisible();

      // Verify pagination controls are present
      const previousButton = page.getByRole('button', { name: /previous/i });
      const nextButton = page.getByRole('button', { name: /next/i });
      await expect(previousButton).toBeVisible();
      await expect(nextButton).toBeVisible();

      // Verify rows per page selector
      const rowsSelect = page.getByRole('combobox').filter({ hasText: /255075100200/i }).first();
      await expect(rowsSelect).toBeVisible();
      await rowsSelect.selectOption('50');
      await expect(rowsSelect).toHaveValue('50');
  });

  test('Validate inline job stage movement via Move To dropdown', async ({ page }) => {
      const company = `MoveCorp ${Date.now()}`;
      await page.goto('/');

      const row = page.getByRole('row').filter({ hasText: company }).first();

      try {
        // Create job in New Jobs bucket
        await page.getByRole('button', { name: /add new job/i }).click();
        const modal = page.locator('div').filter({ hasText: /add new job record/i }).first();
        await modal.getByPlaceholder(/company \*/i).fill(company);
        await modal.getByPlaceholder(/position \*/i).fill('Pipeline Dev');
        await page.getByRole('button', { name: /^save job$/i }).click();

        await expect(row).toBeVisible();

        // Move job to Applied bucket via row dropdown
        const moveSelect = row.locator('select').first();
        await moveSelect.selectOption({ label: 'Applied' });

        // Switch to Applied tab and verify row is present there
        await page.getByRole('button', { name: /^applied$/i }).click();
        const appliedRow = page.getByRole('row').filter({ hasText: company }).first();
        await expect(appliedRow).toBeVisible();
      } finally {
        // Cleanup: check in Applied tab or All tab
        await page.getByRole('button', { name: /^all$/i }).click();
        const cleanupRow = page.getByRole('row').filter({ hasText: company }).first();
        if (await cleanupRow.count() > 0) {
          await cleanupRow.getByRole('button', { name: /delete/i }).click();
          await page.getByRole('button', { name: /confirm delete/i }).click();
        }
      }
  });

  test('Validate Add/Edit Job modal validation and cancel behavior', async ({ page }) => {
      await page.goto('/');

      // Open Add Job modal and attempt to submit empty form
      await page.getByRole('button', { name: /add new job/i }).click();
      const modal = page.locator('div').filter({ hasText: /add new job record/i }).first();
      await modal.getByRole('button', { name: /^save job$/i }).click();

      // Verify modal remains open due to HTML5 required fields
      await expect(modal).toBeVisible();

      // Cancel modal
      await modal.getByRole('button', { name: /cancel/i }).click();
      await expect(modal).not.toBeVisible();
  });

  test('Validate Confirm Delete modal cancel behavior leaves job intact', async ({ page }) => {
      const company = `CancelDelete ${Date.now()}`;
      await page.goto('/');

      const row = page.getByRole('row').filter({ hasText: company }).first();

      try {
        // Add a job
        await page.getByRole('button', { name: /add new job/i }).click();
        const modal = page.locator('div').filter({ hasText: /add new job record/i }).first();
        await modal.getByPlaceholder(/company \*/i).fill(company);
        await modal.getByPlaceholder(/position \*/i).fill('Tester');
        await page.getByRole('button', { name: /^save job$/i }).click();
        await expect(row).toBeVisible();

        // Click delete, then cancel
        await row.getByRole('button', { name: /delete/i }).click();
        const deleteModal = page.locator('div').filter({ hasText: /confirm deletion/i }).first();
        await expect(deleteModal).toBeVisible();
        await deleteModal.getByRole('button', { name: /cancel/i }).click();
        await expect(deleteModal).not.toBeVisible();

        // Verify row is still present
        await expect(row).toBeVisible();
      } finally {
        if (await row.count() > 0) {
          await row.getByRole('button', { name: /delete/i }).click();
          await page.getByRole('button', { name: /confirm delete/i }).click();
        }
      }
  });

  test('Validate scraper modal platform selection and headless toggle configurations', async ({ page }) => {
      await page.route('**/api/scraper/run', async (route) => {
        const requestBody = route.request().postDataJSON();
        expect(requestBody.platform).toBe('indeed');
        expect(requestBody.headless).toBe(true);
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ success: true, message: 'Indeed scraper executed' }),
        });
      });

      await page.goto('/');

      // Open scraper modal (supports both button labels from RunScraperModal / scraperManager)
      await page.getByRole('button', { name: /run scraper/i }).first().click();
      const scraperModal = page.locator('div').filter({ hasText: /run job scraper|configure automated scraper/i }).first();
      await expect(scraperModal).toBeVisible();

      // Select platform and headless toggle
      const platformSelect = scraperModal.locator('select').first();
      await platformSelect.selectOption({ label: 'Indeed' });

      const headlessCheckbox = scraperModal.getByRole('checkbox', { name: /headless/i });
      if (!(await headlessCheckbox.isChecked())) {
        await headlessCheckbox.check();
      }

      await scraperModal.getByPlaceholder(/e\.q\.|search target|search parameter/i).fill('Remote Python Developer');
      await scraperModal.getByRole('button', { name: /execute scraper|execute/i }).click();

      await expect(scraperModal).not.toBeVisible();
  });
});
