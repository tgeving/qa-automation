import { Page, expect } from '@playwright/test';

export async function waitForAppReady(page: Page) {
  await expect(page.locator('body')).toBeVisible();
}
