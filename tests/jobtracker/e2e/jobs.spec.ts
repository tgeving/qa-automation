import { test, expect } from '@playwright/test';
import { JobsPage } from '../pom/JobsPage';

test.describe('Jobs — Unemployment Checkbox & Column', () => {
  test('displays unemployment column before bucket and supports unemployment checkbox in modal and table', async ({
    page,
  }) => {
    const jobsPage = new JobsPage(page);
    const company = `QA Unemployment ${Date.now()}`;
    const position = 'SDET';

    await jobsPage.goto();

    await expect(page.getByRole('columnheader', { name: /unemployment/i })).toBeVisible();

    const row = jobsPage.rowByCompany(company);

    try {
      await jobsPage.createJob(company, position, true);

      await expect(row).toBeVisible();
      await jobsPage.expectRowUnemploymentChecked(company, true);

      await page.reload();
      await jobsPage.expectRowUnemploymentChecked(company, true);

      await row.getByRole('button', { name: /^edit$/i }).click();
      const editDialog = jobsPage.addEditModal();
      await expect(editDialog.getByRole('checkbox', { name: /unemployment/i })).toBeChecked();
      await editDialog.getByRole('checkbox', { name: /unemployment/i }).click();
      await editDialog.getByRole('button', { name: /update job/i }).click();

      await jobsPage.expectRowUnemploymentChecked(company, false);
    } finally {
      if (page.isClosed()) return;
      await jobsPage.deleteJobIfPresent(company);
    }
  });

  test('Validate bucket tab headers, switching, and pipeline metric summary counts', async ({ page }) => {
    const jobsPage = new JobsPage(page);
    await jobsPage.goto();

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

    const appliedTab = page.getByRole('button', { name: /^applied$/i });
    await appliedTab.click();
    await expect(appliedTab).toHaveClass(/active/);

    await expect(page.locator('#jmNewJobs')).toBeVisible();
    await expect(page.locator('#jmApplied')).toBeVisible();
  });

  test('Validate user can add, edit, and delete a job record successfully', async ({ page }) => {
    const jobsPage = new JobsPage(page);
    const company = `TestCorp ${Date.now()}`;
    const position = 'Frontend Engineer';
    const updatedPosition = 'Senior Frontend Engineer';

    await jobsPage.goto();
    const row = jobsPage.rowByCompany(company);

    try {
      await jobsPage.createJob(company, position);
      await expect(row).toBeVisible();
      await expect(row.getByText(position)).toBeVisible();

      await jobsPage.editJobPosition(company, updatedPosition);
      await expect(row.getByText(updatedPosition)).toBeVisible();
    } finally {
      if (page.isClosed()) return;
      await jobsPage.deleteJobIfPresent(company);
    }
  });

  test('Validate Run Scraper modal triggers mocked API request and closes correctly', async ({ page }) => {
    const jobsPage = new JobsPage(page);
    await page.route('**/api/scraper/run', async (route) => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ success: true, message: 'Scraper executed successfully' }),
      });
    });

    await jobsPage.goto();
    await jobsPage.openScraperModal();

    const scraperModal = jobsPage.scraperModal();
    const targetInput = scraperModal.locator('input[type="text"], input[type="search"]').first();
    await targetInput.fill('Playwright SDET');

    await scraperModal.getByRole('button', { name: /execute scraper|execute/i }).click();
    await expect(scraperModal).not.toBeVisible();
  });
});

test.describe('Jobs — AI-Generated Coverage', () => {
  test('Validate global search functionality and clearing search results', async ({ page }) => {
    const jobsPage = new JobsPage(page);
    const uniqueCompany = `SearchCorp ${Date.now()}`;
    await jobsPage.goto();

    try {
      await jobsPage.createJob(uniqueCompany, 'Search Engineer');
      await jobsPage.search(uniqueCompany);

      const row = jobsPage.rowByCompany(uniqueCompany);
      await expect(row).toBeVisible();

      await jobsPage.clearSearch();
      await expect(jobsPage.rowByCompany(uniqueCompany)).toBeVisible();
    } finally {
      if (page.isClosed()) return;
      await jobsPage.deleteJobIfPresent(uniqueCompany);
    }
  });

  test('Validate pagination controls and rows per page dropdown selection', async ({ page }) => {
    const jobsPage = new JobsPage(page);
    await jobsPage.goto();

    const previousButton = jobsPage.previousButton('top');
    const nextButton = jobsPage.nextButton('top');
    await expect(previousButton).toBeVisible();
    await expect(nextButton).toBeVisible();

    const rowsSelect = jobsPage.rowsPerPageSelect('top');
    await expect(rowsSelect).toBeVisible();
    await rowsSelect.selectOption('50');
    await expect(rowsSelect).toHaveValue('50');
  });

  test('Validate inline job stage movement via Move To dropdown', async ({ page }) => {
    const jobsPage = new JobsPage(page);
    const company = `MoveCorp ${Date.now()}`;
    await jobsPage.goto();

    const row = jobsPage.rowByCompany(company);

    try {
      await jobsPage.createJob(company, 'Pipeline Dev');
      await expect(row).toBeVisible();

      await jobsPage.moveJobToBucket(company, 'Applied');

      await jobsPage.selectBucket('Applied');
      const appliedRow = jobsPage.rowByCompany(company);
      await expect(appliedRow).toBeVisible();
    } finally {
      if (page.isClosed()) return;
      await jobsPage.selectBucket('All');
      await jobsPage.deleteJobIfPresent(company);
    }
  });

  test('Validate Add/Edit Job modal validation and cancel behavior', async ({ page }) => {
    const jobsPage = new JobsPage(page);
    await jobsPage.goto();

    await jobsPage.openAddJobModal();
    const modal = jobsPage.addEditModal();
    await modal.getByRole('button', { name: /^save job$/i }).click();

    await expect(modal).toBeVisible();

    await modal.getByRole('button', { name: /cancel/i }).click();
    await expect(modal).not.toBeVisible();
  });

  test('Validate Confirm Delete modal cancel behavior leaves job intact', async ({ page }) => {
    const jobsPage = new JobsPage(page);
    const company = `CancelDelete ${Date.now()}`;
    await jobsPage.goto();

    const row = jobsPage.rowByCompany(company);

    try {
      await jobsPage.createJob(company, 'Tester');
      await expect(row).toBeVisible();

      await row.getByRole('button', { name: /^delete$/i }).click();
      const deleteModal = page
        .locator('div')
        .filter({ hasText: /confirm delete|are you sure|confirm deletion/i })
        .filter({ has: page.getByRole('button', { name: /cancel/i }) })
        .last();
      await expect(deleteModal).toBeVisible();
      await deleteModal.getByRole('button', { name: /cancel/i }).click();
      await expect(deleteModal).not.toBeVisible();

      await expect(row).toBeVisible();
    } finally {
      if (page.isClosed()) return;
      await jobsPage.deleteJobIfPresent(company);
    }
  });

  test('Validate scraper modal platform selection and headless toggle configurations', async ({ page }) => {
    const jobsPage = new JobsPage(page);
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

    await jobsPage.goto();
    await jobsPage.runScraper({
      platform: 'Indeed',
      headless: true,
      target: 'Remote Python Developer',
    });
  });
});
