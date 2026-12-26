import { expect, test } from "@playwright/test";
import { checkPage, clearLimits, signUp } from "./helpers";

test.beforeEach(clearLimits);

test("a person turns on the dark theme for this device", async ({ page }) => {
  await signUp(page);
  const scheme = () => page.evaluate(() => document.documentElement.style.colorScheme);
  const toggle = page.getByRole("button", { name: "Dark theme" });
  await expect(toggle).toHaveAttribute("aria-pressed", "false");
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-pressed", "true");
  expect(await scheme()).toBe("dark");
  await checkPage(page);

  await page.getByRole("navigation").getByRole("link", { name: "Settings", exact: true }).click();
  await expect(page.getByRole("button", { name: "Save sales rules" })).toBeVisible();
  await checkPage(page);

  await page.reload();
  await expect(toggle).toHaveAttribute("aria-pressed", "true");
  expect(await scheme()).toBe("dark");

  await page.emulateMedia({ media: "print" });
  expect(await page.evaluate(() => getComputedStyle(document.body).backgroundColor)).toBe("rgb(255, 255, 255)");
});
