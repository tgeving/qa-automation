import { Page, expect } from '@playwright/test';

export class JobsPageHelper {
  constructor(private readonly page: Page) {}

  async goto() {
    await this.page.goto('/');
    await expect(this.page.getByRole('heading', { name: /jobfinder/i })).toBeVisible();
  }

  async openAddJobModal() {
    const trigger = this.page.getByRole('button', { name: /add job|new job|\+/i }).first();
    await trigger.click();
  }

  async setUnemploymentChecked(checked: boolean) {
    const toggle = this.page.getByRole('checkbox', { name: /unemployment/i });
    if (await toggle.count()) {
      await toggle.setChecked(checked);
    }
  }
}
