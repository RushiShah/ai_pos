import { expect, test } from "@playwright/test";
import { checkPage, clearLimits, openShift, PASSWORD, signIn, signUp } from "./helpers";

test.beforeEach(clearLimits);

test("expenses, accounts, journal, reports with drill-down and the dashboard", async ({ page }) => {
  test.setTimeout(180_000);
  const owner = await signUp(page);
  const nav = (name: string) => page.getByRole("navigation").getByRole("link", { name, exact: true }).click();
  const dialog = page.getByRole("dialog");

  const me = await (await page.request.get("/api/v1/auth/me")).json();
  const headers = { "X-CSRF-Token": me.csrf_token };
  const branch = (await (await page.request.get("/api/v1/branches")).json())[0].id;
  await page.request.post("/api/v1/registers", { headers, data: { branch_id: branch, name: "Till 1", code: "T1" } });
  await page.request.post("/api/v1/products",
    { headers, data: { name: "Lamp", price: "1000", cost: "600", barcodes: ["111"], track_stock: true } });
  await nav("My security");
  await page.getByLabel("New till PIN (6 to 12 digits)").fill("482913");
  await page.getByLabel("Your account password").fill(PASSWORD);
  await page.getByRole("button", { name: "Set till PIN" }).click();
  await expect(page.getByText("Saved", { exact: true })).toBeVisible();
  await page.goto("/pos");
  await page.getByRole("button", { name: "Set up till" }).click();
  await page.getByLabel("Till PIN").fill("482913");
  await page.getByRole("button", { name: "Unlock" }).click();
  await openShift(page);
  await page.getByLabel("Scan or search (F2)").fill("111");
  await page.keyboard.press("Enter");
  await page.getByRole("button", { name: "Pay (F9)" }).click();
  const uploaded = page.waitForResponse((r) => r.url().endsWith("/api/v1/pos/sales") && r.ok());
  await dialog.getByRole("button", { name: "Complete sale" }).click();
  await uploaded;
  await expect(page.getByText("Online · all sent")).toBeVisible();

  await signIn(page, owner);
  await expect(page.getByRole("link", { name: /^Net sales/ })).toContainText("1000.00");
  await expect(page.getByRole("link", { name: /^Gross profit/ })).toContainText("400.00");
  await checkPage(page);

  await nav("Finance");
  await page.getByLabel("New category").fill("Rent");
  await page.getByRole("button", { name: "Add category" }).click();
  await page.getByRole("button", { name: "Add expense" }).click();
  await dialog.getByLabel("Amount including tax").fill("150");
  await dialog.getByLabel(/Receipt file/).setInputFiles({ name: "rent.txt", mimeType: "text/plain", buffer: Buffer.from("paid") });
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("link", { name: "rent.txt" })).toBeVisible();
  await checkPage(page);
  await page.getByRole("button", { name: "Cash and bank" }).click();
  await expect(page.getByText("Nothing here yet")).toHaveCount(2); // both lists in: the form stops moving
  await page.getByLabel("Account name").fill("Main bank");
  await page.getByLabel("Opening balance").fill("500");
  await page.getByRole("button", { name: "Add account" }).click();
  await expect(page.getByRole("cell", { name: "Main bank", exact: true })).toBeVisible();
  await checkPage(page);
  await page.getByRole("button", { name: "Books" }).click();
  const journal = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download journal (CSV)" }).click();
  expect((await journal).suggestedFilename()).toMatch(/^journal-/);
  await checkPage(page);

  await nav("Reports");
  await page.getByLabel("Group by").selectOption("product");
  await expect(page.getByRole("cell", { name: "Lamp", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Sales for Lamp" }).click();
  await expect(dialog.getByRole("cell", { name: "Olive Owner" })).toBeVisible();
  await dialog.getByRole("button", { name: "Close" }).click();
  const excel = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download Excel" }).click();
  expect((await excel).suggestedFilename()).toMatch(/\.xlsx$/);
  await page.getByLabel("View name").fill("By product");
  await page.getByRole("button", { name: "Save view" }).click();
  await expect(page.getByRole("button", { name: "By product" })).toBeVisible();
  await page.getByLabel("Schedule name").fill("Morning sales");
  await page.getByRole("button", { name: "Schedule email" }).click();
  await expect(page.getByRole("list", { name: "Schedules" })).toContainText("Morning sales");
  await checkPage(page);
  await page.getByLabel("Report", { exact: true }).selectOption("profit_loss");
  await expect(page.getByRole("row", { name: /Net profit/ })).toContainText("250.00");
  await checkPage(page);
});
