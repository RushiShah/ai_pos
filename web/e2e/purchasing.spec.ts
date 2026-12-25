import { expect, test } from "@playwright/test";
import { checkPage, clearLimits, signUp } from "./helpers";

test.beforeEach(clearLimits);

test("order, receive, match the invoice and pay the supplier", async ({ page }) => {
  test.setTimeout(120_000);
  await signUp(page);
  const nav = (name: string) => page.getByRole("navigation").getByRole("link", { name, exact: true }).click();
  const dialog = page.getByRole("dialog");
  const tab = (name: string) =>
    page.getByRole("group", { name: "Purchasing sections" }).getByRole("button", { name }).click();

  const me = await (await page.request.get("/api/v1/auth/me")).json();
  const headers = { "X-CSRF-Token": me.csrf_token };
  await page.request.post("/api/v1/products", { headers, data: { name: "Rice", price: "100" } });

  await nav("Purchasing");
  await tab("Suppliers");
  await page.getByRole("button", { name: "Add supplier" }).click();
  await dialog.getByLabel("Name").fill("Grain Co");
  await dialog.getByLabel("Days to pay").fill("30");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("row", { name: /Grain Co/ })).toBeVisible();

  await tab("Orders and receipts");
  await page.getByRole("button", { name: "New order" }).click();
  await dialog.getByLabel("Quantity 1").fill("10");
  await dialog.getByLabel("Cost of one 1").fill("50");
  await dialog.getByRole("button", { name: "Save" }).click();
  await page.getByRole("button", { name: "Approve PO-000001" }).click();
  await page.getByRole("button", { name: "Receive PO-000001" }).click();
  await dialog.getByRole("button", { name: "Receive" }).click();
  await expect(page.getByRole("row", { name: /PO-000001.*received/ }).first()).toBeVisible();
  await checkPage(page);

  await tab("Invoices");
  await page.getByRole("button", { name: "Enter invoice" }).click();
  await dialog.getByLabel("For order").selectOption({ label: "PO-000001" });
  await dialog.getByLabel("Invoice number").fill("INV-7");
  await dialog.getByLabel("Invoice date").fill("2026-01-10");
  await dialog.getByLabel("Quantity 1").fill("10");
  await dialog.getByLabel("Cost of one 1").fill("50");
  await dialog.getByLabel("Invoice total").fill("500");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("row", { name: /INV-7/ })).toContainText("matched");
  await checkPage(page);

  await tab("Suppliers");
  await page.getByRole("button", { name: "View Grain Co" }).click();
  await expect(dialog.getByText("Owed 500.00")).toBeVisible();
  await dialog.getByLabel("Amount paid").fill("200");
  await dialog.getByLabel("Payment date").fill("2026-02-01");
  await dialog.getByRole("button", { name: "Record payment" }).click();
  await expect(dialog.getByText("Owed 300.00")).toBeVisible();
  await checkPage(page);
});
