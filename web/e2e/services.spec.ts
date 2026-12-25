import { expect, test } from "@playwright/test";
import { checkPage, clearLimits, signUp } from "./helpers";

test.beforeEach(clearLimits);

test("book an appointment, sign up a member and take in a repair", async ({ page }) => {
  test.setTimeout(180_000);
  await signUp(page);
  const nav = (name: string) => page.getByRole("navigation").getByRole("link", { name, exact: true }).click();
  const dialog = page.getByRole("dialog");
  const me = await (await page.request.get("/api/v1/auth/me")).json();
  const headers = { "X-CSRF-Token": me.csrf_token };
  await page.request.post("/api/v1/customers", { headers, data: { name: "Asha", phone: "0700000001" } });
  await page.request.post("/api/v1/products", { headers, data: { name: "Haircut", price: "800", type: "service" } });
  await page.request.post("/api/v1/products", { headers, data: { name: "Screen", price: "4000", type: "service" } });
  for (const key of ["salon", "gym", "repair"]) {
    await page.request.post(`/api/v1/modules/${key}/activate`, { headers });
  }
  await page.goto("/appointments");

  await page.getByRole("button", { name: "Setup" }).click();
  await page.getByLabel("Product", { exact: true }).selectOption({ label: "Haircut" });
  await page.getByRole("button", { name: "Save service" }).click();
  await expect(page.getByRole("list", { name: "Services set up" })).toContainText("Haircut");
  await checkPage(page);
  await page.getByRole("button", { name: "Diary" }).click();
  await page.getByLabel("Customer").selectOption({ label: "Asha · 0700000001" });
  await page.getByLabel("Service").selectOption({ label: "Haircut · 60 min" });
  await page.getByLabel("With").selectOption({ label: "Olive Owner" });
  await page.getByLabel("Date and time").fill("2027-03-01T10:00");
  await page.getByRole("button", { name: "Book appointment" }).click();
  await expect(page.getByRole("cell", { name: "Asha" })).toBeVisible();
  await page.getByRole("button", { name: "Complete and bill" }).click();
  await expect(page.getByRole("status").filter({ hasText: "waiting at the till" })).toBeVisible();
  await checkPage(page);

  await nav("Memberships");
  await page.getByRole("button", { name: "Plans" }).click();
  await page.getByLabel("Plan name").fill("Monthly");
  await page.getByLabel("Price per period").fill("3000");
  await page.getByRole("button", { name: "Add plan" }).click();
  await expect(page.getByRole("cell", { name: "Monthly" })).toBeVisible();
  await page.getByRole("button", { name: "Members and door" }).click();
  await page.getByLabel("Customer").selectOption({ label: "Asha · 0700000001" });
  await page.getByLabel("Plan").selectOption({ label: "Monthly · 3000.00" });
  await page.getByRole("button", { name: "Sign up" }).click();
  await expect(page.getByRole("cell", { name: "unpaid" })).toBeVisible();
  await page.getByLabel("Member code or phone").fill("0700000001");
  await page.getByRole("button", { name: "Check in" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "The fee is not paid" })).toBeVisible();
  await checkPage(page);

  await nav("Repairs");
  // the page before also has a Customer list, so wait for this one
  await expect(page.getByRole("heading", { name: "Repairs", level: 1 })).toBeVisible();
  await page.getByLabel("Customer").selectOption({ label: "Asha · 0700000001" });
  await page.getByLabel("Device or equipment").fill("Phone X");
  await page.getByLabel("Problem reported").fill("Cracked screen");
  await page.getByRole("button", { name: "Take in" }).click();
  await dialog.getByLabel("Part or labour").selectOption({ label: "Screen" });
  await dialog.getByRole("button", { name: "Add line" }).click();
  await dialog.getByLabel("Diagnosis").fill("Replace the screen");
  await dialog.getByRole("button", { name: "Save estimate" }).click();
  await expect(dialog.getByText("Estimate: 4000.00")).toBeVisible();
  await dialog.getByRole("button", { name: "Customer approved" }).click();
  await dialog.getByRole("button", { name: "Start repair" }).click();
  await dialog.getByRole("button", { name: "Ready and bill" }).click();
  await expect(dialog.getByRole("status")).toContainText("waiting at the till");
  await checkPage(page);
});
