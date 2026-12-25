import { expect, test } from "@playwright/test";
import { checkPage, clearLimits, signUp } from "./helpers";

test.beforeEach(clearLimits);

test("receive a batch, transfer it, count it and see what it is worth", async ({ page }) => {
  test.setTimeout(120_000);
  await signUp(page);
  const nav = (name: string) => page.getByRole("navigation").getByRole("link", { name, exact: true }).click();
  const dialog = page.getByRole("dialog");
  const tab = (name: string) => page.getByRole("group", { name: "Stock sections" }).getByRole("button", { name }).click();

  const me = await (await page.request.get("/api/v1/auth/me")).json();
  const headers = { "X-CSRF-Token": me.csrf_token };
  const branch = (await (await page.request.get("/api/v1/branches")).json())[0].id;
  await page.request.post("/api/v1/warehouses", { headers, data: { branch_id: branch, name: "Back store" } });
  await page.request.post("/api/v1/products", { headers, data: { name: "Milk", price: "60", tracking: "batch" } });
  const warehouses = await (await page.request.get("/api/v1/warehouses")).json();
  const main = warehouses.find((w: any) => w.name !== "Back store").name;

  await nav("Stock");
  await page.getByRole("button", { name: "Record movement" }).click();
  await dialog.getByLabel("Warehouse").selectOption({ label: main });
  await dialog.getByLabel("Quantity").fill("10");
  await dialog.getByLabel("Cost of one").fill("40");
  await dialog.getByLabel("Batch").fill("B1");
  await dialog.getByLabel("Expiry date").fill("2099-01-01");
  await dialog.getByLabel("Reason").fill("Delivery");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog).toHaveCount(0);
  await page.getByRole("button", { name: `Reorder settings for Milk in ${main}` }).click();
  await dialog.getByLabel("Reorder when at or below").fill("8");
  await dialog.getByLabel("Quantity to order").fill("24");
  await dialog.getByRole("button", { name: "Save" }).click();
  await checkPage(page);

  await tab("Transfers");
  await page.getByRole("button", { name: "New transfer" }).click();
  await dialog.getByLabel("From").selectOption({ label: main });
  await dialog.getByLabel("To").selectOption({ label: "Back store" });
  await dialog.getByLabel("Quantity 1").fill("4");
  await dialog.getByRole("button", { name: "Save" }).click();
  await page.getByRole("button", { name: "Dispatch TR-000001" }).click();
  await page.getByRole("button", { name: "Receive TR-000001" }).click();
  await dialog.getByLabel("Arrived: Milk").fill("3");
  await dialog.getByRole("button", { name: "Receive" }).click();
  await expect(page.getByRole("row", { name: /TR-000001/ })).toContainText("3 arrived");
  await checkPage(page);

  await tab("Stock levels");
  await expect(page.getByRole("region", { name: "Needs reordering" })).toContainText("24");

  await tab("Counts");
  await page.getByRole("button", { name: "New count" }).click();
  await dialog.getByLabel("Warehouse").selectOption({ label: main });
  await dialog.getByRole("button", { name: "Start counting" }).click();
  await page.getByRole("button", { name: "Enter figures for CNT-000001" }).click();
  await dialog.getByLabel("Counted: Milk").fill("5");
  await dialog.getByRole("button", { name: "Submit figures" }).click();
  await page.getByRole("button", { name: "Review CNT-000001" }).click();
  await expect(dialog.getByRole("row", { name: /Milk/ })).toContainText("-1");
  await checkPage(page);
  await dialog.getByRole("button", { name: "Approve and post" }).click();
  await expect(page.getByRole("row", { name: /CNT-000001/ })).toContainText("posted");

  await tab("Batches");
  await page.getByRole("button", { name: "Trace B1" }).first().click();
  await expect(dialog.getByRole("list", { name: "Movements" })).toContainText("Count CNT-000001");
  await checkPage(page);
  await dialog.getByRole("button", { name: "Close" }).click();

  await tab("Valuation");
  await expect(page.getByText(/Stock is worth/)).toContainText("320");
  await checkPage(page);
});
