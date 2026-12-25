import { expect, test } from "@playwright/test";
import { checkPage, clearLimits, openShift, PASSWORD, signIn, signUp } from "./helpers";

test.beforeEach(clearLimits);

test("shelf labels, a restricted sale at the till and a trade order", async ({ page }) => {
  test.setTimeout(180_000);
  const owner = await signUp(page);
  const nav = (name: string) => page.getByRole("navigation").getByRole("link", { name, exact: true }).click();
  const dialog = page.getByRole("dialog");
  const me = await (await page.request.get("/api/v1/auth/me")).json();
  const headers = { "X-CSRF-Token": me.csrf_token };
  const branch = (await (await page.request.get("/api/v1/branches")).json())[0].id;
  await page.request.post("/api/v1/registers", { headers, data: { branch_id: branch, name: "Till 1", code: "T1" } });
  await page.request.post("/api/v1/customers", { headers, data: { name: "Duka Ltd" } });
  const made = await (await page.request.post("/api/v1/products",
    { headers, data: { name: "Codeine", price: "300", type: "service", barcodes: ["900"] } })).json();
  for (const key of ["retail", "pharmacy", "wholesale"]) {
    await page.request.post(`/api/v1/modules/${key}/activate`, { headers });
  }

  await page.goto("/labels");
  await page.getByLabel("Products to label").selectOption({ label: "Codeine" });
  await expect(page.getByRole("img", { name: "Barcode 900" })).toBeVisible();
  await checkPage(page);

  await nav("Pharmacy");
  await page.getByLabel("Product", { exact: true }).selectOption(made.id);
  await page.getByLabel("Minimum age").fill("18");
  await page.getByLabel("Needs a prescription").check();
  await page.getByRole("button", { name: "Restrict", exact: true }).click();
  await expect(page.getByRole("cell", { name: "Required" })).toBeVisible();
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
  await page.getByLabel("Scan or search (F2)").fill("900");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("button", { name: "Pay (F9)" })).toBeDisabled();
  await page.getByLabel("Customer is 18 or older").check();
  await page.getByLabel("Prescription reference for Codeine").fill("RX-7");
  await checkPage(page);
  await page.getByRole("button", { name: "Pay (F9)" }).click();
  // wait for the upload itself: the badge can still read "all sent" before the sale is queued
  const uploaded = page.waitForResponse((r) => r.url().endsWith("/api/v1/pos/sales") && r.ok());
  await dialog.getByRole("button", { name: "Complete sale" }).click();
  await uploaded;

  await signIn(page, owner);
  await nav("Pharmacy");
  await page.getByRole("button", { name: "Register" }).click();
  await expect(page.getByRole("cell", { name: "RX-7" })).toBeVisible();
  await checkPage(page);

  await nav("Wholesale");
  await page.getByLabel("Product", { exact: true }).selectOption(made.id);
  await page.getByLabel("Quantity", { exact: true }).fill("4");
  await page.getByRole("button", { name: "Add line" }).click();
  await page.getByLabel("Customer").selectOption({ label: "Duka Ltd" });
  await page.getByRole("button", { name: "Create order" }).click();
  await page.getByRole("button", { name: "WO-00001" }).click();
  await dialog.getByRole("button", { name: "Deliver and bill" }).click();
  await expect(dialog.getByRole("region", { name: "DN-00001" })).toContainText("4 x Codeine");
  await checkPage(page);
});
