import { expect, test } from "@playwright/test";
import { checkPage, clearLimits, signUp } from "./helpers";

test.beforeEach(clearLimits);

test("an owner connects simulated services and works with them", async ({ page }) => {
  test.setTimeout(150_000);
  await signUp(page);
  const me = await (await page.request.get("/api/v1/auth/me")).json();
  const headers = { "X-CSRF-Token": me.csrf_token };
  await page.request.post("/api/v1/products",
    { headers, data: { name: "Lamp", sku: "LAMP", price: "1000", track_stock: false } });
  const nav = (name: string) => page.getByRole("navigation").getByRole("link", { name, exact: true }).click();
  await nav("Connections");
  await expect(page.getByText("Nothing is connected yet")).toBeVisible();
  const connect = async (kind: string, name: string) => {
    await page.getByLabel("Kind of service").selectOption(kind);
    await page.getByLabel("Name for the connection").fill(name);
    await page.getByRole("button", { name: "Connect" }).click();
    await expect(page.getByRole("region", { name })).toBeVisible();
  };

  await connect("delivery", "Quick Eats");
  const app = page.getByRole("region", { name: "Quick Eats" });
  await app.getByLabel("How it behaves").selectOption("down");
  await app.getByRole("button", { name: "Simulate an incoming order" }).click();
  await expect(app.getByRole("alert")).toContainText("not answering");
  await app.getByLabel("How it behaves").selectOption("ok");
  await app.getByRole("button", { name: "Try again" }).click();
  await expect(app.getByRole("cell", { name: /Received DELIVERY-0001/ })).toBeVisible();

  await connect("courier", "Swift Parcels");
  const courier = page.getByRole("region", { name: "Swift Parcels" });
  await courier.getByRole("button", { name: /^Book ON-/ }).click();
  await expect(courier.getByLabel("Shipping label")).toContainText("Simulated Street");

  await connect("accounting", "Books Online");
  const books = page.getByRole("region", { name: "Books Online" });
  await books.getByRole("button", { name: "Send journal" }).click();
  await expect(books.getByRole("cell", { name: /journal entries/ })).toBeVisible();

  await connect("payroll", "Pay Run");
  const pay = page.getByRole("region", { name: "Pay Run" });
  await pay.getByRole("button", { name: "Send to payroll" }).click();
  await expect(pay.getByText("not a statutory payroll calculation")).toBeVisible();

  await connect("store", "Web Market");
  const store = page.getByRole("region", { name: "Web Market" });
  await store.getByRole("button", { name: "Send prices and stock" }).click();
  await expect(store.getByRole("cell", { name: /Sent 1 products/ })).toBeVisible();
  await checkPage(page);
});
