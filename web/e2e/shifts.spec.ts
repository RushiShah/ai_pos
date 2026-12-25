import { expect, test } from "@playwright/test";
import { checkPage, clearLimits, PASSWORD, signIn, signUp } from "./helpers";

test.beforeEach(clearLimits);

test("open a shift, move cash, count offline and sign off", async ({ page, context }) => {
  test.setTimeout(120_000);
  const owner = await signUp(page);
  const nav = (name: string) => page.getByRole("navigation").getByRole("link", { name, exact: true }).click();
  const dialog = page.getByRole("dialog");

  const me = await (await page.request.get("/api/v1/auth/me")).json();
  const headers = { "X-CSRF-Token": me.csrf_token };
  const branch = (await (await page.request.get("/api/v1/branches")).json())[0].id;
  await page.request.post("/api/v1/registers", { headers, data: { branch_id: branch, name: "Till 1", code: "T1" } });
  await page.request.post("/api/v1/products",
    { headers, data: { name: "Lamp", price: "1000", barcodes: ["111"], track_stock: false } });
  await nav("My security");
  await page.getByLabel("New till PIN (6 to 12 digits)").fill("482913");
  await page.getByLabel("Your account password").fill(PASSWORD);
  await page.getByRole("button", { name: "Set till PIN" }).click();
  await expect(page.getByText("Saved", { exact: true })).toBeVisible();

  await page.goto("/pos");
  await page.getByRole("button", { name: "Set up till" }).click();
  const unlock = async () => {
    await page.getByLabel("Till PIN").fill("482913");
    await page.getByRole("button", { name: "Unlock" }).click();
  };
  await unlock();

  // nothing can be sold until the drawer is opened with a float
  await expect(page.getByLabel("Scan or search (F2)")).toHaveCount(0);
  await checkPage(page);
  await page.getByLabel("Opening float").fill("500");
  await page.getByRole("button", { name: "Open shift" }).click();
  await page.getByLabel("Scan or search (F2)").fill("111");
  await page.keyboard.press("Enter");
  await page.getByRole("button", { name: "Pay (F9)" }).click();
  await dialog.getByRole("button", { name: "Complete sale" }).click();
  await page.getByRole("button", { name: "New sale" }).click();

  await page.getByRole("button", { name: "Shift", exact: true }).click();
  await dialog.getByLabel("What is happening").selectOption("paid_out");
  await dialog.getByLabel("Amount").fill("200");
  await dialog.getByLabel("Reason").fill("Window cleaner");
  await dialog.getByRole("button", { name: "Record" }).click();
  await expect(dialog.getByRole("status")).toContainText("Recorded");
  await checkPage(page);
  await dialog.getByRole("button", { name: "Interim report" }).click();
  await expect(dialog.getByRole("region", { name: "Shift report" }).getByText("Paid out", { exact: true })).toBeVisible();
  await expect(dialog.getByText("Expected in drawer")).toHaveCount(0); // counted blind
  await dialog.getByRole("button", { name: "Close", exact: true }).click();

  // closing works with no network
  await page.waitForFunction(async () => !!(await (await caches.open("pos-v1")).match("/pos")));
  await context.setOffline(true);
  await page.reload();
  await unlock();
  await page.getByRole("button", { name: "Shift", exact: true }).click();
  await dialog.getByLabel("Cash counted").fill("1290");
  await dialog.getByRole("button", { name: "Close shift" }).click();
  await expect(page.getByLabel("Opening float")).toBeVisible();
  await expect(page.getByText("1 waiting to send")).toBeVisible();
  await context.setOffline(false);
  await page.getByRole("button", { name: "Sync now" }).click();
  await expect(page.getByText("Online · all sent")).toBeVisible();

  await signIn(page, owner);
  await expect(page.getByRole("heading", { level: 1, name: "Acme Traders" })).toBeVisible();
  await nav("Shifts");
  await expect(page.getByRole("row", { name: /Till 1/ })).toContainText("-10.00"); // 500 + 1000 - 200, counted 1290
  await checkPage(page);
  await page.getByRole("button", { name: /View Till 1/ }).click();
  await expect(dialog.getByText("Expected in drawer")).toBeVisible();
  await dialog.getByRole("button", { name: "Sign off" }).click();
  await expect(dialog.getByRole("alert")).toContainText("Explain the difference");
  await dialog.getByLabel("Explanation").fill("Wrong change given");
  await dialog.getByRole("button", { name: "Sign off" }).click();
  await expect(dialog.getByText("Signed off by Olive Owner")).toBeVisible();
  await checkPage(page);
});
