import { expect, test } from "@playwright/test";
import { checkPage, clearLimits, openShift, PASSWORD, signIn, signUp } from "./helpers";

test.beforeEach(clearLimits);

test("split, terminal, gift card, balance and offline cash only", async ({ page, context }) => {
  test.setTimeout(150_000);
  const owner = await signUp(page);
  const nav = (name: string) => page.getByRole("navigation").getByRole("link", { name, exact: true }).click();
  const dialog = page.getByRole("dialog");

  await nav("Settings");
  for (const name of ["Card (shop's own machine)", "Gift card", "Card terminal (simulated)"]) {
    await page.getByLabel(name).check();
  }
  await page.getByLabel("Fees in percent").fill("card: 2");
  await page.getByRole("button", { name: "Save payment rules" }).click();
  await expect(page.getByText("Saved", { exact: true })).toBeVisible();
  await checkPage(page);

  const me = await (await page.request.get("/api/v1/auth/me")).json();
  const headers = { "X-CSRF-Token": me.csrf_token };
  const branch = (await (await page.request.get("/api/v1/branches")).json())[0].id;
  await page.request.post("/api/v1/registers", { headers, data: { branch_id: branch, name: "Till 1", code: "T1" } });
  const lamp = await page.request.post("/api/v1/products",
    { headers, data: { name: "Lamp", price: "1000", barcodes: ["111"], track_stock: false } });
  expect(lamp.status()).toBe(201);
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
  await openShift(page);
  const receipt = page.getByRole("region", { name: "Receipt" });
  const scan = async () => {
    await page.getByLabel("Scan or search (F2)").fill("111");
    await page.keyboard.press("Enter");
    await page.getByRole("button", { name: "Pay (F9)" }).click();
  };
  const next = () => page.getByRole("button", { name: "New sale" }).click();

  // sell a gift card
  await page.getByRole("button", { name: "Sell gift card" }).click();
  await dialog.getByLabel("Amount received").fill("300");
  await dialog.getByRole("button", { name: "Record payment" }).click();
  const code = (await dialog.getByRole("status").innerText()).match(/card (\w{12})/)![1];
  await dialog.getByRole("button", { name: "Close" }).click();

  // gift card, then a declined terminal, then the terminal after a lost reply
  await scan();
  await dialog.getByLabel("Payment method").selectOption("gift_card");
  await dialog.getByLabel("Amount").fill("300");
  await dialog.getByLabel("Gift card code").fill(code);
  await dialog.getByRole("button", { name: "Add payment" }).click();
  await expect(dialog.getByText("Still owed: 700.00")).toBeVisible();
  await dialog.getByLabel("Payment method").selectOption("terminal");
  await dialog.getByLabel("Simulated result").selectOption("decline");
  await dialog.getByRole("button", { name: "Add payment" }).click();
  await expect(dialog.getByRole("alert")).toContainText("declined");
  await checkPage(page);
  await dialog.getByLabel("Simulated result").selectOption("timeout");
  await dialog.getByRole("button", { name: "Complete sale" }).click();
  await expect(receipt).toContainText("Gift card");
  await expect(receipt).toContainText("700.00");
  await next();

  // closing the payment screen gives the gift card its money back
  await page.getByRole("button", { name: "Sell gift card" }).click();
  await dialog.getByLabel("Amount received").fill("50");
  await dialog.getByRole("button", { name: "Record payment" }).click();
  const second = (await dialog.getByRole("status").innerText()).match(/card (\w{12})/)![1];
  await dialog.getByRole("button", { name: "Close" }).click();
  await scan();
  await dialog.getByLabel("Payment method").selectOption("gift_card");
  await dialog.getByLabel("Amount").fill("50");
  await dialog.getByLabel("Gift card code").fill(second);
  // the server holds the money but the reply is lost: trying again must not find the card empty
  await page.route("**/pos/authorisations", async (route) => {
    await route.fetch();
    await route.abort();
  }, { times: 1 });
  await dialog.getByRole("button", { name: "Add payment" }).click();
  await expect(dialog.getByRole("alert")).toContainText("could not be reached");
  await dialog.getByRole("button", { name: "Add payment" }).click();
  await expect(dialog.getByText("Still owed: 950.00")).toBeVisible();
  await dialog.getByRole("button", { name: "Close" }).click();
  await page.getByRole("button", { name: "Pay (F9)" }).click();
  await dialog.getByLabel("Payment method").selectOption("gift_card");
  await dialog.getByLabel("Amount").fill("50");
  await dialog.getByLabel("Gift card code").fill(second);
  await dialog.getByRole("button", { name: "Add payment" }).click();
  await expect(dialog.getByText("Still owed: 950.00")).toBeVisible();
  await dialog.getByLabel("Payment method").selectOption("cash");
  await dialog.getByRole("button", { name: "Complete sale" }).click();
  await expect(receipt).toContainText("950.00");
  await next();

  // part payment by a named customer, paid off at the till
  await page.getByLabel("Scan or search (F2)").fill("111");
  await page.keyboard.press("Enter");
  await page.getByText("Customer and notes").click();
  await page.getByLabel("Customer name").fill("Asha");
  await page.getByRole("button", { name: "Pay (F9)" }).click();
  await dialog.getByLabel("Cash received").fill("400");
  await dialog.getByRole("button", { name: "Add payment" }).click();
  // with the send held back, the till must never claim "all sent" alongside the new receipt
  await expect(page.getByText("Online · all sent")).toBeVisible();
  let release = () => {};
  const held = new Promise<void>((resolve) => { release = resolve; });
  await page.route("**/api/v1/pos/sales", async (route) => { await held; await route.continue(); });
  await page.evaluate(() => {
    const seen = new MutationObserver(() => {
      if (!document.body.textContent?.includes("Balance due")) return;
      document.body.dataset.statusAtReceipt = document.querySelector("[role=status].badge")?.textContent ?? "";
      seen.disconnect();
    });
    seen.observe(document.body, { subtree: true, childList: true, characterData: true });
  });
  await dialog.getByRole("button", { name: "Leave 600.00 to pay later" }).click();
  await expect(receipt).toContainText("Balance due");
  await expect(page.locator("body")).toHaveAttribute("data-status-at-receipt", "Online · 1 waiting to send");
  release();
  await expect(page.getByText("Online · all sent")).toBeVisible();
  await page.unroute("**/api/v1/pos/sales");
  await next();
  await page.getByRole("button", { name: "Unpaid sales" }).click();
  await page.getByRole("button", { name: /Take payment for/ }).click();
  await dialog.getByLabel("Paid by").selectOption("card");
  await dialog.getByRole("button", { name: "Record payment" }).click();
  await expect(dialog.getByRole("status")).toContainText("now owes KES 0.00");
  await dialog.getByRole("button", { name: "Close" }).click();

  // with no network only cash is offered
  await page.waitForFunction(async () => !!(await (await caches.open("pos-v1")).match("/pos")));
  await context.setOffline(true);
  await page.reload();
  await unlock();
  await scan();
  await expect(dialog.getByLabel("Payment method")).toHaveCount(0);
  await dialog.getByRole("button", { name: "Complete sale" }).click();
  await expect(receipt).toContainText("1 × Lamp");
  await context.setOffline(false);
  await next();
  await page.getByRole("button", { name: "Sync now" }).click();
  await expect(page.getByText("Online · all sent")).toBeVisible();

  await signIn(page, owner);
  await expect(page.getByRole("heading", { level: 1, name: "Acme Traders" })).toBeVisible();
  await nav("Sales");
  await page.getByLabel("Needs review only").check();
  await expect(page.getByText("Nothing here yet")).toBeVisible(); // every payment added up
  await page.getByRole("button", { name: "Payments" }).click();
  await expect(page.getByRole("row", { name: /\bcard\b/ })).toContainText("12.00"); // 2% of 600
  await expect(page.getByRole("row", { name: /gift_card/ })).toContainText("350.00");
  await checkPage(page);
});
