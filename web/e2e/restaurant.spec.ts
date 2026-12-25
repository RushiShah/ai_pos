import { expect, test } from "@playwright/test";
import { checkPage, clearLimits, openShift, PASSWORD, signIn, signUp } from "./helpers";

test.beforeEach(clearLimits);

test("a table orders, the kitchen cooks it and the till takes the money", async ({ page }) => {
  test.setTimeout(180_000);
  const owner = await signUp(page);
  const nav = (name: string) => page.getByRole("navigation").getByRole("link", { name, exact: true }).click();
  const dialog = page.getByRole("dialog");
  const me = await (await page.request.get("/api/v1/auth/me")).json();
  const headers = { "X-CSRF-Token": me.csrf_token };
  const branch = (await (await page.request.get("/api/v1/branches")).json())[0].id;
  await page.request.post("/api/v1/registers", { headers, data: { branch_id: branch, name: "Till 1", code: "T1" } });
  await page.request.post("/api/v1/products", { headers, data: { name: "Burger", price: "500", type: "service" } });

  await nav("Modules");
  await page.locator("section", { has: page.getByRole("heading", { name: "Restaurant and food service" }) })
    .getByRole("button", { name: "Turn on" }).click();
  await nav("Restaurant");
  await page.getByRole("button", { name: "Setup" }).click();
  await page.getByLabel("Table name").fill("Table 1");
  await page.getByRole("button", { name: "Add table" }).click();
  await expect(page.getByRole("list", { name: "Tables set up" })).toContainText("Table 1");
  await checkPage(page);

  await page.getByRole("button", { name: "Floor and orders" }).click();
  await page.getByRole("button", { name: /^Table 1/ }).click();
  await dialog.getByLabel("Dish").selectOption({ label: "Burger · 500.00" });
  await dialog.getByLabel("Quantity").fill("2");
  await dialog.getByRole("button", { name: "Add to order" }).click();
  await expect(dialog.getByRole("list", { name: "Order lines" })).toContainText("2 × Burger");
  await dialog.getByRole("button", { name: "Send to kitchen" }).click();
  await expect(dialog.getByRole("list", { name: "Order lines" })).toContainText("sent");
  await checkPage(page);
  await dialog.getByRole("button", { name: "Close" }).click();

  await nav("Kitchen");
  await page.getByRole("button", { name: "Start" }).click();
  await page.getByRole("button", { name: "Ready" }).click();
  await checkPage(page);
  await page.getByRole("button", { name: "Served" }).click();
  await expect(page.getByText("Nothing waiting")).toBeVisible();

  await nav("Restaurant");
  await page.getByRole("button", { name: /^Table 1/ }).click();
  await dialog.getByRole("button", { name: "Bill everything" }).click();
  await expect(dialog.getByRole("status")).toContainText("waiting at the till");
  await dialog.getByRole("button", { name: "Close" }).click();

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
  await page.getByRole("button", { name: "Quotes and orders" }).click();
  await dialog.getByRole("button", { name: /Open|Load/ }).first().click();
  await expect(page.getByRole("button", { name: "Pay (F9)" })).toBeEnabled();
  await page.getByRole("button", { name: "Pay (F9)" }).click();
  // wait for the upload itself: the badge can still read "all sent" before the sale is queued
  const uploaded = page.waitForResponse((r) => r.url().endsWith("/api/v1/pos/sales") && r.ok());
  await dialog.getByRole("button", { name: "Complete sale" }).click();
  await uploaded;

  await signIn(page, owner);
  await nav("Sales");
  await expect(page.getByRole("cell", { name: /1,?000\.00/ }).first()).toBeVisible();
});
