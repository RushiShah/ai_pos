import { expect, test } from "@playwright/test";
import { checkPage, clearLimits, openShift, PASSWORD, signIn, signUp } from "./helpers";

test.beforeEach(clearLimits);

test("enrol a till, sell by barcode online, then offline after a reload, then sync", async ({ page, context }) => {
  test.setTimeout(120_000);
  const email = await signUp(page);
  const nav = (name: string) => page.getByRole("navigation").getByRole("link", { name, exact: true }).click();
  const dialog = page.getByRole("dialog");

  await nav("Products");
  await page.getByRole("button", { name: "Add product" }).click();
  await dialog.getByLabel("Name", { exact: true }).fill("Cola 500ml");
  await dialog.getByLabel("Barcodes").fill("5000112");
  await dialog.getByLabel("Selling price").fill("80");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog).toHaveCount(0);

  await nav("Organisation");
  const branch = (await (await page.request.get("/api/v1/branches")).json())[0].id;
  const csrf = (await (await page.request.get("/api/v1/auth/me")).json()).csrf_token;
  const register = await page.request.post("/api/v1/registers",
    { headers: { "X-CSRF-Token": csrf }, data: { branch_id: branch, name: "Till 1", code: "T1" } });
  expect(register.status()).toBe(201);

  await nav("My security");
  await page.getByLabel("New till PIN (6 to 12 digits)").fill("482913");
  await page.getByLabel("Your account password").fill(PASSWORD);
  await page.getByRole("button", { name: "Set till PIN" }).click();
  await expect(page.getByText("Saved", { exact: true })).toBeVisible();

  await page.goto("/pos");
  await page.getByRole("button", { name: "Set up till" }).click();
  await expect(page.getByRole("heading", { name: "Unlock the till" })).toBeVisible();
  expect((await page.request.get("/api/v1/auth/me")).status()).toBe(401); // the manager is signed out

  const unlock = async () => {
    await page.getByLabel("Till PIN").fill("482913");
    await page.getByRole("button", { name: "Unlock" }).click();
  };
  await page.getByLabel("Till PIN").fill("000000");
  await page.getByRole("button", { name: "Unlock" }).click();
  await expect(page.getByText("That PIN is not right.")).toBeVisible();
  await unlock();
  await openShift(page);

  // keyboard only: scan, pay, complete
  const sell = async (quantity: number) => {
    for (let i = 0; i < quantity; i++) {
      await page.getByLabel("Scan or search (F2)").fill("5000112");
      await page.keyboard.press("Enter");
    }
    await expect(page.getByLabel("Quantity of Cola 500ml")).toHaveValue(String(quantity));
    await page.keyboard.press("F9");
    await page.getByLabel("Cash received").fill("500");
    await page.keyboard.press("Enter");
    await expect(page.getByRole("region", { name: "Receipt" })).toContainText(`${quantity} × Cola 500ml`);
  };
  await sell(2);
  await expect(page.getByText("Sale complete. Change: KES 340.00")).toBeVisible();
  await expect(page.getByText("Online · all sent")).toBeVisible();
  await checkPage(page);
  await page.getByRole("button", { name: "New sale" }).click();
  await checkPage(page);

  // the service worker must be holding the till before the network goes
  await page.waitForFunction(async () => !!(await (await caches.open("pos-v1")).match("/pos")));
  await context.setOffline(true);
  await page.waitForTimeout(6000); // nothing queued must not read as "online"
  await expect(page.getByText("Offline · all sent")).toBeVisible();
  await page.reload();
  await unlock();
  await sell(3);
  await expect(page.getByText("Offline · 1 waiting to send")).toBeVisible();
  await page.reload(); // the queued sale survives a restart
  await expect(page.getByText(/1 waiting to send/)).toBeVisible();

  await context.setOffline(false);
  await page.getByRole("button", { name: "Sync now" }).click();
  await expect(page.getByText("Online · all sent")).toBeVisible();

  await signIn(page, email);
  await expect(page.getByRole("heading", { level: 1, name: "Acme Traders" })).toBeVisible();
  await nav("Sales");
  await expect(page.getByRole("cell", { name: "KES 240.00" })).toBeVisible();
  await expect(page.getByRole("cell", { name: "KES 160.00" })).toBeVisible();
  await expect(page.getByRole("row")).toHaveCount(3);
  await checkPage(page);
  // nothing was received into stock, so both sales are waiting to be reviewed
  await page.getByLabel("Needs review only").check();
  await page.getByRole("button", { name: /View MAIN-T1-1-00002/ }).click();
  await expect(dialog.getByText("Stock went below zero")).toBeVisible();
  await dialog.getByLabel("What did you check?").fill("Delivery not yet received in the system");
  await dialog.getByRole("button", { name: "Mark as reviewed" }).click();
  await expect(dialog.getByText(/Reviewed:/)).toBeVisible();
  await dialog.getByRole("button", { name: "Reprint receipt" }).click();
  await expect(dialog.locator("pre")).toContainText("3 x Cola 500ml");
  await dialog.getByRole("button", { name: "Close" }).click();

  // a switched-off till stays off, even after a reload with no network
  await page.goto("/pos");
  await expect(page.getByText("Online · all sent")).toBeVisible();
  const token = await page.evaluate(() => new Promise<any>((resolve) => {
    indexedDB.open("pos-till").onsuccess = (e: any) => {
      e.target.result.transaction("kv").objectStore("kv").get("device").onsuccess = (r: any) => resolve(r.target.result);
    };
  }));
  const me = await (await page.request.get("/api/v1/auth/me")).json();
  await page.request.post(`/api/v1/pos/devices/${token.id}/revoke`, { headers: { "X-CSRF-Token": me.csrf_token } });
  await page.getByRole("button", { name: "Sync now" }).click();
  await expect(page.getByText(/switched off/)).toBeVisible();
  await page.waitForTimeout(12_000);
  await context.setOffline(true);
  await page.reload();
  await expect(page.getByText(/switched off/)).toBeVisible();
});
