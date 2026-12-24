import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { checkPage, clearLimits, PASSWORD, signIn, signUp } from "./helpers";

test.beforeEach(clearLimits);

test("business profile is saved", async ({ page }) => {
  await signUp(page);
  await page.getByRole("link", { name: "Organisation" }).click();
  await page.getByLabel("Trading name").fill("Acme Corner Shop");
  await page.getByLabel("Contact phone").fill("+254 700 000000");
  await page.getByLabel("Receipt footer").fill("Thank you");
  await page.getByRole("button", { name: "Save profile" }).click();
  await expect(page.getByText("Saved", { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Trading name")).toHaveValue("Acme Corner Shop");
  await expect(page.getByLabel("Receipt footer")).toHaveValue("Thank you");
  await checkPage(page);
});

test("opening hours, holidays and tax registrations are saved", async ({ page }) => {
  await signUp(page);
  await page.getByRole("link", { name: "Organisation" }).click();
  const dialog = page.getByRole("dialog");

  await page.getByRole("button", { name: "Hours for Main branch" }).click();
  await dialog.getByLabel("Monday opens").fill("08:00");
  await dialog.getByLabel("Monday closes").fill("17:30");
  await dialog.getByLabel("Holidays").fill("2027-01-01, 2027-12-25");
  await checkPage(page);
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog).toHaveCount(0);
  await page.getByRole("button", { name: "Hours for Main branch" }).click();
  await expect(dialog.getByLabel("Monday closes")).toHaveValue("17:30");
  await expect(dialog.getByLabel("Holidays")).toHaveValue("2027-01-01, 2027-12-25");
  await dialog.getByLabel("Holidays").fill("next week");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog.getByRole("alert")).toBeVisible();
  await dialog.getByRole("button", { name: "Close" }).click();

  await page.getByRole("button", { name: "Tax registrations for Acme Traders" }).click();
  await dialog.getByLabel("Registrations").fill("VAT: P051234567X");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog).toHaveCount(0);
  await page.getByRole("button", { name: "Tax registrations for Acme Traders" }).click();
  await expect(dialog.getByLabel("Registrations")).toHaveValue("VAT: P051234567X");
});

test("data can be downloaded and the business closed", async ({ page }) => {
  const email = await signUp(page);
  await page.getByRole("link", { name: "Settings" }).click();
  const downloading = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download all data" }).click();
  const file = await (await downloading).path();
  expect(JSON.parse(readFileSync(file, "utf8")).tables.branches[0].code).toBe("MAIN");

  await page.getByRole("button", { name: "Close business" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Your password").fill("wrong wrong wrong");
  await dialog.getByRole("button", { name: "Close permanently" }).click();
  await expect(dialog.getByRole("alert")).toContainText("Password is incorrect");
  await dialog.getByLabel("Your password").fill(PASSWORD);
  await dialog.getByRole("button", { name: "Close permanently" }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await signIn(page, email);
  await expect(page.getByText("This business account is not active")).toBeVisible();
});

test("simulated single sign-on is offered and marked", async ({ page, context }) => {
  const email = await signUp(page);
  await context.clearCookies();
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByRole("button", { name: "Single sign-on (Simulated)" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Acme Traders" })).toBeVisible();
});
