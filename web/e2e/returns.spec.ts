import { expect, test } from "@playwright/test";
import { checkPage, clearLimits, openShift, PASSWORD, signIn, signUp } from "./helpers";

test.beforeEach(clearLimits);

test("return, exchange, and give a deposit back", async ({ page }) => {
  test.setTimeout(150_000);
  const owner = await signUp(page);
  const nav = (name: string) => page.getByRole("navigation").getByRole("link", { name, exact: true }).click();
  const dialog = page.getByRole("dialog");

  const me = await (await page.request.get("/api/v1/auth/me")).json();
  const headers = { "X-CSRF-Token": me.csrf_token };
  const branch = (await (await page.request.get("/api/v1/branches")).json())[0].id;
  await page.request.post("/api/v1/registers", { headers, data: { branch_id: branch, name: "Till 1", code: "T1" } });
  for (const [name, price, code] of [["Lamp", "1000", "111"], ["Desk", "1500", "222"]]) {
    await page.request.post("/api/v1/products",
      { headers, data: { name, price, barcodes: [code], track_stock: false } });
  }
  await page.request.put("/api/v1/settings/sales.orders_enabled", { headers, data: { value: true } });
  await nav("My security");
  await page.getByLabel("New till PIN (6 to 12 digits)").fill("482913");
  await page.getByLabel("Your account password").fill(PASSWORD);
  await page.getByRole("button", { name: "Set till PIN" }).click();
  await expect(page.getByText("Saved", { exact: true })).toBeVisible();

  await page.goto("/pos");
  await page.getByRole("button", { name: "Set up till" }).click();
  await page.getByLabel("Till PIN").fill("482913");
  await page.getByRole("button", { name: "Unlock" }).click();
  await openShift(page, "500");
  const scan = async (code: string) => {
    await page.getByLabel("Scan or search (F2)").fill(code);
    await page.keyboard.press("Enter");
  };
  const receipt = page.getByRole("region", { name: "Receipt" });
  const sell = async () => {
    await scan("111");
    await scan("111");
    await page.getByRole("button", { name: "Pay (F9)" }).click();
    const uploaded = page.waitForResponse((r) => r.url().endsWith("/api/v1/pos/sales") && r.ok());
    await dialog.getByRole("button", { name: "Complete sale" }).click();
    await uploaded;
    const number = (await receipt.innerText()).match(/Receipt (\S+)/)![1];
    await expect(page.getByText("Online · all sent")).toBeVisible();
    await page.getByRole("button", { name: "New sale" }).click();
    return number;
  };
  const number = await sell();

  // one lamp comes back for cash
  await page.getByRole("button", { name: "Returns" }).click();
  await dialog.getByLabel("Receipt number, customer or phone").fill(number);
  await dialog.getByRole("button", { name: "Find" }).click();
  await dialog.getByRole("button", { name: `Open ${number}` }).click();
  await dialog.getByLabel("Return quantity of Lamp").fill("1");
  await dialog.getByRole("button", { name: "Work out refund" }).click();
  await expect(dialog.getByText("To give back: KES 1000.00")).toBeVisible();
  await checkPage(page);
  await dialog.getByLabel("Why is it coming back?").fill("Broken shade");
  await dialog.getByRole("button", { name: "Complete return" }).click();
  await expect(dialog.getByRole("status")).toContainText("CN-000001");
  await expect(dialog.locator("pre")).toContainText("Refunded by Cash: 1000.00");
  await dialog.getByRole("button", { name: "Close" }).click();

  // the other one is swapped for a desk; only the difference is paid
  await scan("222");
  await page.getByRole("button", { name: "Returns" }).click();
  await dialog.getByLabel("Receipt number, customer or phone").fill(number);
  await dialog.getByRole("button", { name: "Find" }).click();
  await dialog.getByRole("button", { name: `Open ${number}` }).click();
  await dialog.getByLabel("Return quantity of Lamp").fill("1");
  await dialog.getByRole("button", { name: "Work out refund" }).click();
  await dialog.getByLabel("Use towards the basket (KES 1500.00)").check();
  await expect(dialog.getByText("Customer pays: KES 500.00")).toBeVisible();
  await dialog.getByLabel("Why is it coming back?").fill("Wants a desk");
  await dialog.getByRole("button", { name: "Complete return" }).click();
  await expect(dialog.getByText(/Exchange sale /)).toBeVisible();
  await dialog.getByRole("button", { name: "Close" }).click();
  await expect(page.getByText("Scan or tap a product to start")).toBeVisible();

  // an order's deposit is taken and given back
  await scan("111");
  await page.getByRole("button", { name: "Save as order" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Saved SO-000001" })).toBeVisible();
  await page.getByRole("button", { name: "Quotes and orders" }).click();
  await dialog.getByRole("button", { name: "Take deposit on SO-000001" }).click();
  await dialog.getByLabel("Amount received").fill("300");
  await dialog.getByRole("button", { name: "Record payment" }).click();
  await dialog.getByRole("button", { name: "Close" }).click();
  await page.getByRole("button", { name: "Quotes and orders" }).click();
  await dialog.getByRole("button", { name: "Cancel and refund SO-000001" }).click();
  await dialog.getByRole("button", { name: "Refund deposit and cancel" }).click();
  await expect(page.getByText("SO-000001 cancelled and its deposit refunded")).toBeVisible();

  // the drawer: 500 float + 2000 sold - 1000 refunded + 500 difference + 300 - 300
  await page.getByRole("button", { name: "Shift", exact: true }).click();
  await dialog.getByLabel("Cash counted").fill("2000");
  const closed = page.waitForResponse("**/pos/shifts/close"); // "all sent" can show before it is queued
  await dialog.getByRole("button", { name: "Close shift" }).click();
  await closed;

  await signIn(page, owner);
  await expect(page.getByRole("heading", { level: 1, name: "Acme Traders" })).toBeVisible();
  await nav("Shifts");
  const shift = page.getByRole("row", { name: /Till 1/ });
  await expect(shift.getByRole("cell", { name: "2000.00", exact: true })).toHaveCount(2); // expected and counted
  await expect(shift.getByRole("cell", { name: "0.00", exact: true })).toBeVisible();
  await nav("Sales");
  await page.getByRole("button", { name: `View ${number}` }).click();
  await expect(dialog.getByRole("region", { name: "Return CN-000002" })).toContainText("Wants a desk");
  await checkPage(page);
  await dialog.getByRole("button", { name: "Close" }).click();
  await nav("Settings");
  await page.getByLabel("Days to return").fill("14");
  await page.getByRole("button", { name: "Save return rules" }).click();
  await expect(page.getByText("Saved", { exact: true })).toBeVisible();
  await checkPage(page);
});
