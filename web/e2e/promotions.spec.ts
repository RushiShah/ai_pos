import { expect, test } from "@playwright/test";
import { checkPage, clearLimits, openShift, PASSWORD, signIn, signUp } from "./helpers";

test.beforeEach(clearLimits);

test("an offer and a coupon on the till, loyalty points and the customer record", async ({ page }) => {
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

  await nav("Settings");
  await page.getByLabel("Customers earn points").check();
  await page.getByRole("button", { name: "Save loyalty rules" }).click();
  await expect(page.getByText("Saved", { exact: true })).toBeVisible();

  await nav("Customers");
  await page.getByRole("button", { name: "Add customer" }).click();
  await dialog.getByLabel("Name").fill("Asha");
  await dialog.getByLabel("Phone").fill("0700111222");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("cell", { name: "Asha", exact: true })).toBeVisible();

  await nav("Promotions");
  const offer = async (name: string, value: string, code = "") => {
    await page.getByRole("button", { name: "Add offer" }).click();
    await dialog.getByLabel("Name on the receipt").fill(name);
    await dialog.getByLabel("Percent off").fill(value);
    await dialog.getByLabel("Coupon code").fill(code);
    await dialog.getByRole("button", { name: "Save" }).click();
    await expect(page.getByRole("cell", { name, exact: true })).toBeVisible();
  };
  await offer("Week sale", "10");
  await offer("Voucher", "50", "HALF");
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
  await expect(page.getByText("KES 900.00")).toBeVisible(); // the offer applies by itself
  await page.getByLabel("Coupon code").fill("half");
  await expect(page.getByText("KES 450.00")).toBeVisible();
  await page.getByText("Customer and notes").click();
  await page.getByLabel("Customer name").fill("Ash");
  await page.getByRole("button", { name: /Use Asha/ }).click();
  await checkPage(page);
  await page.getByRole("button", { name: "Pay (F9)" }).click();
  const uploaded = page.waitForResponse((r) => r.url().endsWith("/api/v1/pos/sales") && r.ok());
  await dialog.getByRole("button", { name: "Complete sale" }).click();
  await uploaded;
  await expect(page.getByRole("region", { name: "Receipt" })).toContainText("Voucher");
  await expect(page.getByText("Online · all sent")).toBeVisible();

  await signIn(page, owner);
  await nav("Customers");
  await page.getByRole("button", { name: "Open Asha" }).click();
  await expect(dialog).toContainText("Spent 450.00 in 1 visit(s)");
  await expect(dialog).toContainText("450 points");
  await dialog.getByLabel("Points to turn into credit").fill("100");
  await dialog.getByRole("button", { name: "Redeem" }).click();
  await expect(dialog).toContainText("Credit 1.00");
  await checkPage(page);
  await dialog.getByRole("button", { name: "Close" }).click();

  await nav("Sales");
  await expect(page.getByText("price differs")).toHaveCount(0);
});
