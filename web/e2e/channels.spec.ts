import { expect, test } from "@playwright/test";
import { checkPage, clearLimits, signUp } from "./helpers";

test.beforeEach(clearLimits);

test("an online order, an API key, notifications and the assistant", async ({ page }) => {
  test.setTimeout(180_000);
  await signUp(page);
  const nav = (name: string | RegExp) =>
    page.getByRole("navigation").getByRole("link", { name, exact: typeof name === "string" }).click();
  const me = await (await page.request.get("/api/v1/auth/me")).json();
  const headers = { "X-CSRF-Token": me.csrf_token };
  await page.request.post("/api/v1/products", { headers, data: { name: "Lamp", price: "1000", type: "service" } });

  await nav("Online orders");
  await page.getByLabel("Channel name").fill("Web shop");
  await page.getByRole("button", { name: "Add channel" }).click();
  await expect(page.getByRole("list", { name: "Channels" })).toContainText("Web shop");
  await page.getByLabel("Customer name").fill("Amina");
  await page.getByLabel("Phone").fill("0722000000");
  await page.getByLabel("Product", { exact: true }).selectOption({ label: "Lamp" });
  await page.getByLabel("Already paid").check();
  await page.getByRole("button", { name: "Place order" }).click();
  for (const step of ["Start picking", "Ready", "Collected"]) {
    await page.getByRole("button", { name: step, exact: true }).click();
  }
  await expect(page.getByRole("cell", { name: /collected · collect/ })).toBeVisible();
  await checkPage(page);

  await nav("Integrations");
  await page.getByLabel("Key name").fill("Shop");
  await page.getByLabel("Read products, prices and availability").check();
  await page.getByRole("button", { name: "Create key" }).click();
  await expect(page.getByText(/pk_live_/)).toBeVisible();
  await checkPage(page);

  await nav(/^Notifications/);
  await expect(page.getByRole("heading", { level: 1, name: "Notifications" })).toBeVisible();
  await checkPage(page);
  await page.getByRole("button", { name: "Message log" }).click();
  await expect(page.getByRole("cell", { name: "0722000000" }).first()).toBeVisible();
  await checkPage(page);

  await nav("Assistant");
  await page.getByLabel("Your question").fill("What were sales today?");
  await page.getByRole("button", { name: "Ask", exact: true }).last().click();
  await expect(page.getByText(/1,?000\.00/).first()).toBeVisible();
  await checkPage(page);
  await page.getByRole("button", { name: "Actions" }).click();
  await page.getByLabel("Product", { exact: true }).selectOption({ label: "Lamp" });
  await page.getByLabel("New price").fill("1200");
  await page.getByRole("button", { name: "Preview price change" }).click();
  await page.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByRole("cell", { name: "Price changed" })).toBeVisible();
  await checkPage(page);
  for (const tab of ["Forecast", "Unusual activity", "Insights", "Writing help", "History and controls"]) {
    await page.getByRole("button", { name: tab, exact: true }).click();
    await checkPage(page);
  }
});
