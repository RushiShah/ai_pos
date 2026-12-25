import { expect, test } from "@playwright/test";
import { checkPage, clearLimits, openShift, PASSWORD, signUp } from "./helpers";

test.beforeEach(clearLimits);

test("a customer scans and pays by card without the staff controls", async ({ page }) => {
  await signUp(page);
  const me = await (await page.request.get("/api/v1/auth/me")).json();
  const headers = { "X-CSRF-Token": me.csrf_token };
  const branch = (await (await page.request.get("/api/v1/branches")).json())[0].id;
  await page.request.post("/api/v1/registers", { headers, data: { branch_id: branch, name: "Till 1", code: "T1" } });
  await page.request.post("/api/v1/products",
    { headers, data: { name: "Lamp", price: "1000", barcodes: ["111"], track_stock: false } });
  const nav = (name: string) => page.getByRole("navigation").getByRole("link", { name, exact: true }).click();
  await nav("Settings");
  await page.getByLabel("Card (shop's own machine)").check();
  await page.getByRole("button", { name: "Save payment rules" }).click();
  await expect(page.getByText("Saved", { exact: true })).toBeVisible();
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

  await page.getByRole("button", { name: "Self-checkout" }).click();
  for (const name of ["Returns", "Lock", "Shift", "Price", "Hold"]) {
    await expect(page.getByRole("button", { name, exact: true })).toHaveCount(0);
  }
  await page.getByLabel("Scan or search (F2)").fill("111");
  await page.keyboard.press("Enter");
  await expect(page.getByLabel("Discount on the whole sale")).toHaveCount(0);
  await checkPage(page);
  await page.getByRole("button", { name: "Pay (F9)" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByLabel("Payment method").locator("option[value=cash]")).toHaveCount(0);
  const sent = page.waitForResponse((r) => r.url().includes("/pos/sales") && r.request().method() === "POST");
  await dialog.getByRole("button", { name: "Complete sale" }).click();
  expect((await (await sent).json()).flags).toEqual([]);
  await page.getByRole("button", { name: "New sale" }).click();

  // handing back to staff asks for the PIN again
  await page.getByRole("button", { name: "Staff" }).click();
  await expect(page.getByLabel("Till PIN")).toBeVisible();
});
