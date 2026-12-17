import { Page, expect, Locator } from '@playwright/test';

export class JobsPageHelper {
  constructor(private readonly page: Page) {}

  async goto() {
    await this.page.goto('/');
    await expect(this.page.getByRole('heading', { name: /jobfinder/i })).toBeVisible();
  }

  async expectUnemploymentColumnHeader() {
    await expect(this.page.getByRole('columnheader', { name: /unemployment/i })).toBeVisible();
  }

  async openAddJobModal() {
    await this.page.getByRole('button', { name: /add new job|add job|new job/i }).first().click();
  }

  async fillJobModal(fields: { company: string; position: string; unemployment?: boolean }) {
    await this.page.getByPlaceholder(/company/i).fill(fields.company);
    await this.page.getByPlaceholder(/position/i).fill(fields.position);
    if (typeof fields.unemployment === 'boolean') {
      const dialog = this.page.getByRole('dialog');
      const checkbox = dialog.getByRole('checkbox', { name: /unemployment/i });
      await checkbox.setChecked(fields.unemployment);
    }
  }

  async submitJobModal() {
    await this.page.getByRole('button', { name: /save job|update job/i }).click();
  }

  async openEditJobModal(companyText: string) {
    const row = this.jobRow(companyText);
    await row.getByRole('button', { name: /edit/i }).click();
  }

  jobRow(companyText: string): Locator {
    return this.page.getByRole('row').filter({ hasText: companyText }).first();
  }

  rowUnemploymentCheckbox(companyText: string): Locator {
    return this.jobRow(companyText).getByRole('checkbox', { name: /unemployment/i });
  }

  async deleteJob(companyText: string) {
    const row = this.jobRow(companyText);
    if (await row.count()) {
      await row.getByRole('button', { name: /delete/i }).click();
      await this.page.getByRole('button', { name: /confirm|delete/i }).last().click();
    }
  }
}
