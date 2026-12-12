import { test, expect } from '@playwright/test';

const BASE_URL = process.env.UI_BASE || 'http://localhost:5173/';

export type BucketKey =
  | 'all'
  | 'new_jobs_found'
  | 'applied'
  | 'waiting_to_hear_back'
  | 'pending'
  | 'withdrew'
  | 'unresponsive'
  | 'declined'
  | 'disappointed';

export interface BucketItem {
  key: BucketKey;
  label: string;
}

export const JobBuckets: BucketItem[] = [
  { key: 'all', label: 'All' },
  { key: 'new_jobs_found', label: 'New Jobs' },
  { key: 'applied', label: 'Applied' },
  { key: 'waiting_to_hear_back', label: 'Waiting To Hear Back' },
  { key: 'pending', label: 'Pending' },
  { key: 'unresponsive', label: 'Unresponsive' },
  { key: 'declined', label: 'Declined' },
  { key: 'withdrew', label: 'Withdrew' },
  { key: 'disappointed', label: 'Disappointed' },
];

test.describe('JobTracker UI Comprehensive Suite', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto(BASE_URL);
    await expect(page.locator('h1')).toHaveText('JobFinder - Application Tracker');
  });

  test('Validate bucket tab headers are named properly in the UI', async ({ page }) => {
    for (const bucket of JobBuckets) {
      await expect(
        page.getByRole('button', { name: bucket.label, exact: true }).first()
      ).toBeVisible();
    }
  });

  test('Validate core control buttons and search bar are present in the UI', async ({ page }) => {
    await expect(page.getByRole('button', { name: 'Add New Job', exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Run Scraper', exact: true })).toBeVisible();
    await expect(page.getByPlaceholder('Search all buckets')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Search', exact: true })).toBeVisible();
  });

  test('Validate that table headers appear properly in the UI', async ({ page }) => {
    const expectedHeaders = [
      'Company',
      'Position',
      'Date Applied',
      'WFH',
      'Link',
      'Notes',
      'Interviews',
      'Move to',
      'Actions',
    ];

    for (const header of expectedHeaders) {
      await expect(
        page.locator('table thead th').filter({ hasText: new RegExp(`^${header}$`, 'i') }).first()
      ).toBeVisible();
    }
  });

  test('Validate "Edit" and "Delete" buttons are present in table rows when rows exist', async ({ page }) => {
    await page.getByRole('button', { name: 'All', exact: true }).click();
    const dataRows = page.locator('table tbody tr').filter({
      has: page.getByRole('button', { name: /edit/i }),
    });

    if ((await dataRows.count()) === 0) {
      test.skip(true, 'No populated job rows available in fresh CI database.');
    }

    const firstRow = dataRows.first();
    await expect(firstRow.getByRole('button', { name: /edit/i }).first()).toBeVisible();
    await expect(firstRow.getByRole('button', { name: /delete/i }).first()).toBeVisible();
  });

  test('Validate Move To column dropdown has the correct bucket options when rows exist', async ({ page }) => {
    await page.getByRole('button', { name: 'All', exact: true }).click();
    const dataRows = page.locator('table tbody tr').filter({
      has: page.locator('select'),
    });

    if ((await dataRows.count()) === 0) {
      test.skip(true, 'No populated job rows available in fresh CI database.');
    }

    const dropdown = dataRows.first().locator('select').first();
    await expect(dropdown).toBeVisible();

    for (const bucket of JobBuckets) {
      if (bucket.key !== 'all') {
        await expect(dropdown.locator('option', { hasText: bucket.label }).first()).toBeAttached();
      }
    }
  });

  test('Validate that button backgrounds update properly when switching tabs', async ({ page }) => {
    const allTab = page.getByRole('button', { name: 'All', exact: true });
    const declinedTab = page.getByRole('button', { name: 'Declined', exact: true });

    await allTab.click();
    await expect(allTab).toHaveClass(/active|btn-primary|selected/i);

    await declinedTab.click();
    await expect(declinedTab).toHaveClass(/active|btn-primary|selected/i);
  });

  test('Validate pipeline metric cards and counts display correctly', async ({ page }) => {
    await expect(page.getByText('Application Pipeline Metrics')).toBeVisible();

    for (const bucket of JobBuckets) {
      if (bucket.key !== 'all') {
        await expect(page.getByText(bucket.label, { exact: false }).first()).toBeVisible();
      }
    }
  });

  test('Validate user can search and clear search results', async ({ page }) => {
    const searchInput = page.getByPlaceholder('Search all buckets');
    await searchInput.fill('Engineer');
    await page.getByRole('button', { name: 'Search', exact: true }).click();

    await expect(page.getByText(/Showing entries/i).first()).toBeVisible();

    const clearButton = page.getByRole('button', { name: /clear/i });
    if (await clearButton.count()) {
      await clearButton.first().click();
    } else {
      await searchInput.fill('');
      await page.getByRole('button', { name: 'Search', exact: true }).click();
    }

    await expect(page.getByText(/Showing entries/i).first()).toBeVisible();
  });

  test('Validate pagination and rows per page controls', async ({ page }) => {
    await page.getByRole('button', { name: 'All', exact: true }).click();
    await expect(page.getByText(/Showing entries \d+ - \d+ of \d+/i).first()).toBeVisible();

    const rowsDropdown = page.locator('select').filter({ hasText: '25' }).last();
    await rowsDropdown.selectOption('50');

    await expect(page.getByText(/Showing entries/i).first()).toBeVisible();
  });

  test('Validate a user can add and delete a new job successfully', async ({ page }) => {
    const uniqueCompany = `Test Company ${Date.now()}`;

    await page.getByRole('button', { name: 'Add New Job', exact: true }).click();

    await expect(page.getByPlaceholder('Company *')).toBeVisible();
    await expect(page.getByPlaceholder('Position *')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Save Job', exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Cancel', exact: true })).toBeVisible();

    await page.getByPlaceholder('Company *').fill(uniqueCompany);
    await page.getByPlaceholder('Position *').fill('QA Automation Engineer');
    await page.getByPlaceholder('Date Applied').fill('2026-12-11');
    await page.getByPlaceholder('WFH (Yes/No/Hybrid)').fill('Yes');
    await page.getByPlaceholder('Job Link').fill('https://example.com/job');
    await page.getByPlaceholder('Notes').fill('Automated E2E smoke test entry');

    const saveResponsePromise = page.waitForResponse(
      (res) => res.request().method() === 'POST' && res.url().includes('/api/')
    );
    await page.getByRole('button', { name: 'Save Job', exact: true }).click();
    const saveResponse = await saveResponsePromise;
    expect(
      saveResponse.ok(),
      `POST failed with ${saveResponse.status()}: ${await saveResponse.text()}`
    ).toBeTruthy();

    await page.getByRole('button', { name: 'All', exact: true }).click();
    const searchInput = page.getByPlaceholder('Search all buckets');
    await searchInput.fill(uniqueCompany);
    await page.getByRole('button', { name: 'Search', exact: true }).click();

    const newJobRow = page.locator('table tbody tr').filter({ hasText: uniqueCompany });
    await expect(newJobRow).toHaveCount(1);

    await newJobRow.getByRole('button', { name: 'Delete', exact: true }).click();

    const confirmButton = page.getByRole('button', { name: 'Confirm Delete', exact: true });
    await expect(confirmButton).toBeVisible();
    await confirmButton.click();

    await expect(page.locator('table tbody tr').filter({ hasText: uniqueCompany })).toHaveCount(0);
  });
});