import { expect, test } from "@playwright/test";
import { checkPage, clearLimits, openShift, PASSWORD, signIn, signUp } from "./helpers";

test.beforeEach(clearLimits);

test("clock in, earn commission on a till sale, take a tip and export payroll", async ({ page }) => {
  test.setTimeout(150_000);
  const owner = await signUp(page);
  const nav = (name: string) => page.getByRole("navigation").getByRole("link", { name, exact: true }).click();
  const dialog = page.getByRole("dialog");

  const me = await (await page.request.get("/api/v1/auth/me")).json();
  const headers = { "X-CSRF-Token": me.csrf_token };
  const branch = (await (await page.request.get("/api/v1/branches")).json())[0].id;
  await page.request.post("/api/v1/registers", { headers, data: { branch_id: branch, name: "Till 1", code: "T1" } });
  await page.request.post("/api/v1/products",
    { headers, data: { name: "Lamp", price: "1000", barcodes: ["111"], track_stock: false } });

  // the clock card on the home page
  await page.getByRole("button", { name: "Clock in" }).click();
  await expect(page.getByText(/Clocked in since/)).toBeVisible();
  await checkPage(page);

  await nav("Staff");
  await page.getByRole("button", { name: "Commission", exact: true }).click();
  await page.getByLabel("Rule name").fill("Floor");
  await page.getByLabel("Percent").fill("5");
  await page.getByRole("button", { name: "Add rule" }).click();
  await expect(page.getByRole("cell", { name: "Floor", exact: true })).toBeVisible();
  await checkPage(page);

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
  await dialog.getByRole("button", { name: "Complete sale" }).click();
  await page.getByRole("button", { name: "New sale" }).click();
  await page.getByRole("button", { name: "Clock and tips" }).click();
  await dialog.getByRole("button", { name: "Start break" }).click();
  await dialog.getByLabel("Tip amount").fill("40");
  await dialog.getByRole("button", { name: "Record tip" }).click();
  await expect(dialog.getByRole("status")).toContainText("Tip of KES 40 recorded");
  await checkPage(page);
  await dialog.getByRole("button", { name: "Close" }).click();
  await expect(page.getByText("Online · all sent")).toBeVisible();

  await signIn(page, owner);
  await expect(page.getByText(/On a break since/)).toBeVisible();
  await nav("Staff");
  await expect(page.getByRole("cell", { name: "Olive Owner", exact: true })).toBeVisible();
  await checkPage(page);
  await page.getByRole("button", { name: "Performance" }).click();
  const row = page.getByRole("row", { name: /Olive Owner/ });
  await expect(row).toContainText("1000.00");
  await expect(row).toContainText("50.00");
  await expect(row).toContainText("40.00");
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download payroll file (CSV)" }).click();
  expect((await download).suggestedFilename()).toMatch(/^payroll-.*\.csv$/);
  await page.getByRole("button", { name: "Employees" }).click();
  await page.getByRole("button", { name: "Edit Olive Owner" }).click();
  await dialog.getByLabel("Job title").fill("Manager");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("cell", { name: "Manager" })).toBeVisible();
  await page.getByRole("button", { name: "Rota" }).click();
  await page.getByRole("button", { name: "Add to rota" }).click();
  await expect(page.getByRole("cell", { name: "09:00" })).toBeVisible();
  await checkPage(page);
});
