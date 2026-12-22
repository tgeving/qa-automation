import { Locator, Page, expect } from '@playwright/test';

export class JobsPage {
  constructor(private readonly page: Page) {}

  async goto(): Promise<void> {
    await this.page.goto('/');
    await expect(this.page.getByRole('heading', { name: /jobfinder/i })).toBeVisible();
  }

  rowByCompany(company: string): Locator {
    return this.page.getByRole('row').filter({ hasText: company }).first();
  }

  addEditModal(): Locator {
    return this.page
      .locator('div')
      .filter({ has: this.page.getByPlaceholder(/company \*/i) })
      .filter({ has: this.page.getByRole('button', { name: /save job|update job/i }) })
      .last();
  }

  scraperModal(): Locator {
    return this.page
      .locator('div')
      .filter({ has: this.page.getByRole('button', { name: /execute/i }) })
      .filter({ has: this.page.locator('select') })
      .last();
  }

  previousButton(position: 'top' | 'bottom' = 'top'): Locator {
    const btns = this.page.getByRole('button', { name: /^previous$/i });
    return position === 'bottom' ? btns.last() : btns.first();
  }

  nextButton(position: 'top' | 'bottom' = 'top'): Locator {
    const btns = this.page.getByRole('button', { name: /^next$/i });
    return position === 'bottom' ? btns.last() : btns.first();
  }

  rowsPerPageSelect(position: 'top' | 'bottom' = 'top'): Locator {
    const selects = this.page.locator('select').filter({ hasText: /25.*50.*75/ });
    return position === 'bottom' ? selects.last() : selects.first();
  }

  async selectBucket(bucketName: string): Promise<void> {
    await this.page.getByRole('button', { name: new RegExp(`^${bucketName}$`, 'i') }).click();
  }

  async search(query: string): Promise<void> {
    const input = this.page.getByPlaceholder(/search all buckets/i);
    await input.fill(query);
    await this.page.getByRole('button', { name: /^search$/i }).click();
  }

  async clearSearch(): Promise<void> {
    const input = this.page.getByPlaceholder(/search all buckets/i);
    await input.fill('');
    await this.page.getByRole('button', { name: /^search$/i }).click();
  }

  async openAddJobModal(): Promise<void> {
    await this.page.getByRole('button', { name: /add new job/i }).click();
    await expect(this.addEditModal()).toBeVisible();
  }

  async createJob(company: string, position: string, unemployment = false): Promise<void> {
    await this.openAddJobModal();
    const modal = this.addEditModal();
    await modal.getByPlaceholder(/company \*/i).fill(company);
    await modal.getByPlaceholder(/position \*/i).fill(position);
    const checkbox = modal.getByRole('checkbox', { name: /unemployment/i });
    if (unemployment) {
      await checkbox.click();
    }
    await modal.getByRole('button', { name: /save job/i }).click();
    await expect(this.rowByCompany(company)).toBeVisible();
  }

  async setRowUnemployment(company: string, checked: boolean): Promise<void> {
    const checkbox = this.rowByCompany(company).getByRole('checkbox', { name: /unemployment/i });
    const current = await checkbox.isChecked();
    if (current !== checked) {
      await checkbox.click();
    }
    if (checked) {
      await expect(checkbox).toBeChecked();
    } else {
      await expect(checkbox).not.toBeChecked();
    }
  }

  async expectRowUnemploymentChecked(company: string, checked: boolean): Promise<void> {
    const checkbox = this.rowByCompany(company).getByRole('checkbox', { name: /unemployment/i });
    if (checked) {
      await expect(checkbox).toBeChecked();
    } else {
      await expect(checkbox).not.toBeChecked();
    }
  }

  async editJobPosition(company: string, nextPosition: string, unemployment?: boolean): Promise<void> {
    await this.rowByCompany(company).getByRole('button', { name: /^edit$/i }).click();
    const modal = this.addEditModal();
    await modal.getByPlaceholder(/position \*/i).fill(nextPosition);
    if (unemployment !== undefined) {
      const checkbox = modal.getByRole('checkbox', { name: /unemployment/i });
      const isChecked = await checkbox.isChecked();
      if (unemployment && !isChecked) await checkbox.click();
      if (!unemployment && isChecked) await checkbox.click();
    }
    await modal.getByRole('button', { name: /update job/i }).click();
  }

  async moveJobToBucket(company: string, targetBucket: string): Promise<void> {
    const row = this.rowByCompany(company);
    await row.locator('select').last().selectOption({ label: targetBucket });
  }

  async deleteJobIfPresent(company: string): Promise<void> {
    if (this.page.isClosed()) return;
    try {
      const row = this.rowByCompany(company);
      if ((await row.count()) === 0) return;

      await row.getByRole('button', { name: /^delete$/i }).click();

      const confirmModal = this.page
        .locator('div')
        .filter({ hasText: /confirm delete|are you sure|confirm deletion/i })
        .filter({ has: this.page.getByRole('button', { name: /cancel/i }) })
        .last();

      const confirmBtn =
        (await confirmModal.count()) > 0
          ? confirmModal.getByRole('button', { name: /confirm|delete/i }).last()
          : this.page.getByRole('button', { name: /confirm delete|delete$/i }).last();

      await confirmBtn.click();
      await expect(row).not.toBeVisible({ timeout: 5000 });
    } catch {
      if (this.page.isClosed()) return;
    }
  }

  async openScraperModal(): Promise<void> {
    await this.page.getByRole('button', { name: /run scraper/i }).first().click();
    await expect(this.scraperModal()).toBeVisible();
  }

  async runScraper(options: { platform?: string; headless?: boolean; target: string }): Promise<void> {
    await this.openScraperModal();
    const modal = this.scraperModal();

    if (options.platform) {
      await modal.locator('select').first().selectOption({ label: options.platform });
    }
    if (options.headless !== undefined) {
      const headlessCheckbox = modal.getByRole('checkbox', { name: /headless/i });
      const isChecked = await headlessCheckbox.isChecked();
      if (options.headless && !isChecked) await headlessCheckbox.click();
      if (!options.headless && isChecked) await headlessCheckbox.click();
    }

    const targetInput = modal.locator('input[type="text"], input[type="search"]').first();
    await targetInput.fill(options.target);
    await modal.getByRole('button', { name: /execute scraper|execute/i }).click();
    await expect(modal).not.toBeVisible();
  }
}
