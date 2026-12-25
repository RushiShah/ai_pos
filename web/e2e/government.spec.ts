import { expect, test } from "@playwright/test";
import { checkPage, clearLimits, emailedLink, PASSWORD, unique } from "./helpers";

test.beforeEach(clearLimits);

test("a UK business sends its VAT return, words a message and signs in by email", async ({ page }) => {
  test.setTimeout(120_000);
  const email = unique("uk");
  await page.goto("/signup");
  await page.getByLabel("Business name").fill("Britannia");
  await page.getByLabel("Your name").fill("Olive Owner");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByLabel("Country").selectOption("GB");
  await page.getByLabel("Currency").selectOption("GBP");
  await page.getByLabel("Time zone").selectOption("Europe/London");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Britannia" })).toBeVisible();
  const nav = (name: string) => page.getByRole("navigation").getByRole("link", { name, exact: true }).click();

  await nav("Taxes");
  await expect(page.getByRole("button", { name: "Save tax rules" })).toBeVisible();
  const today = new Date().toISOString().slice(0, 10);
  await page.getByLabel("From", { exact: true }).fill(`${today.slice(0, 8)}01`);
  await page.getByLabel("To", { exact: true }).fill(today);
  await expect(page.getByLabel("From", { exact: true })).toHaveValue(`${today.slice(0, 8)}01`);
  await page.getByRole("button", { name: "Work out return" }).click();
  await expect(page.getByText("Net VAT to pay or reclaim")).toBeVisible();
  await page.getByRole("button", { name: "Send to HMRC (simulated)" }).click();
  await expect(page.getByRole("list", { name: "Filings" })).toContainText("SIM-");
  await checkPage(page);

  await nav("Notifications");
  await page.getByRole("button", { name: "Customer messages" }).click();
  await page.getByLabel("Language of the wording").selectOption("es");
  await expect(page.getByLabel("Text of order.ready")).toHaveValue("{business}: su pedido {number} está listo.");

  await nav("Settings");
  await page.getByLabel("Sign in by emailed link").selectOption("yes");
  await page.getByRole("button", { name: "Save security" }).click();
  await expect(page.getByText("Saved", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();
  await page.getByRole("link", { name: "Email me a sign-in link" }).click();
  await expect(page.getByRole("button", { name: "Send the link" })).toBeVisible();
  await page.getByLabel("Email").fill(email);
  await page.getByRole("button", { name: "Send the link" }).click();
  await expect(page.getByRole("status")).toContainText("If this address can sign in");
  await checkPage(page);
  await page.goto(await emailedLink(page, email));
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Britannia" })).toBeVisible();
});
