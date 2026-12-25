import { expect, test, type Page } from "@playwright/test";
import { checkPage, clearLimits, emailedLink, openShift, PASSWORD, signIn, signUp, unique } from "./helpers";

test.beforeEach(clearLimits);

test("customers, approval, quote, order, cancel log and invoice", async ({ page, browser }) => {
  test.setTimeout(150_000);
  const owner = await signUp(page);
  const nav = (name: string) => page.getByRole("navigation").getByRole("link", { name, exact: true }).click();
  const dialog = page.getByRole("dialog");
  const setPin = async (p: Page, pin: string) => {
    await p.getByLabel("New till PIN (6 to 12 digits)").fill(pin);
    await p.getByRole("button", { name: "Set till PIN" }).click();
  };

  await nav("Settings");
  await page.getByLabel("Extra sale fields").fill("Table");
  await page.getByLabel("Sales orders", { exact: true }).selectOption("on");
  await page.getByLabel("Invoices", { exact: true }).selectOption("on");
  await page.getByRole("button", { name: "Save sales rules" }).click();
  await expect(page.getByText("Saved", { exact: true })).toBeVisible();
  await checkPage(page);

  await nav("Products");
  await page.getByRole("button", { name: "Add product" }).click();
  await dialog.getByLabel("Name", { exact: true }).fill("Lamp");
  await dialog.getByLabel("Selling price").fill("1000");
  await dialog.getByLabel("Show as quick key on the till").check();
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog).toHaveCount(0);

  await nav("Customers");
  await page.getByRole("button", { name: "Add customer" }).click();
  await dialog.getByLabel("Name").fill("Asha Traders");
  await dialog.getByLabel("Phone").fill("0700111222");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("cell", { name: "Asha Traders", exact: true })).toBeVisible();
  await checkPage(page);

  // a register, the owner's PIN and a cashier with their own
  const me = await (await page.request.get("/api/v1/auth/me")).json();
  const headers = { "X-CSRF-Token": me.csrf_token };
  const branch = (await (await page.request.get("/api/v1/branches")).json())[0].id;
  await page.request.post("/api/v1/registers", { headers, data: { branch_id: branch, name: "Till 1", code: "T1" } });
  await nav("My security");
  await page.getByLabel("Your account password").fill(PASSWORD);
  await setPin(page, "482913");
  await expect(page.getByText("Saved", { exact: true })).toBeVisible();

  const email = unique("cashier");
  await nav("Users");
  await page.getByRole("button", { name: "Invite user" }).click();
  await dialog.getByLabel("Name").fill("Cathy Cashier");
  await dialog.getByLabel("Email").fill(email);
  await dialog.getByLabel("Role").selectOption({ label: "Cashier" });
  await dialog.getByRole("button", { name: "Send invitation" }).click();
  await expect(page.getByRole("cell", { name: email, exact: true })).toBeVisible();
  const other = await (await browser.newContext()).newPage();
  await other.goto(await emailedLink(page, email));
  await other.getByLabel("New password").fill(PASSWORD);
  await other.getByRole("button", { name: "Save" }).click();
  await expect(other.getByText("You can sign in now")).toBeVisible();
  await signIn(other, email);
  await other.getByRole("link", { name: "My security" }).click();
  await other.getByLabel("Your account password").fill(PASSWORD);
  await setPin(other, "111222");
  await expect(other.getByText("Saved", { exact: true })).toBeVisible();

  await page.goto("/pos");
  await page.getByRole("button", { name: "Set up till" }).click();
  await page.getByLabel("Cashier").selectOption({ label: "Cathy Cashier" });
  await page.getByLabel("Till PIN").fill("111222");
  await page.getByRole("button", { name: "Unlock" }).click();
  await openShift(page);

  const receipt = page.getByRole("region", { name: "Receipt" });
  const quickKey = page.getByRole("group", { name: "Quick keys" }).getByRole("button", { name: /Lamp/ });
  const pay = async () => {
    await page.getByLabel("Cash received").fill("5000");
    await page.getByRole("button", { name: "Complete sale" }).click();
  };

  // a changed price needs the manager
  await quickKey.click();
  await page.getByRole("button", { name: "Change price of Lamp" }).click();
  await page.getByLabel("Price of Lamp").fill("700");
  await expect(page.getByText("A manager must approve this")).toBeVisible();
  await page.getByLabel("Table").fill("12");
  await page.getByText("Customer and notes").click();
  await page.getByLabel("Customer phone").fill("0700");
  await page.getByRole("button", { name: /Use Asha Traders/ }).click();
  await page.getByRole("button", { name: "Pay (F9)" }).click();
  await dialog.getByLabel("Manager's till PIN").fill("482913");
  await dialog.getByRole("button", { name: "Approve" }).click();
  await pay();
  await expect(receipt).toContainText("Customer: Asha Traders");
  await expect(receipt).toContainText("Table: 12");
  await expect(receipt).toContainText("700.00");
  await page.getByRole("button", { name: "New sale" }).click();

  // a quote keeps its price when loaded again
  await quickKey.click();
  await page.getByRole("button", { name: "Save as quote" }).click();
  await expect(page.getByText("Saved Q-000001")).toBeVisible();
  await quickKey.click();
  await page.getByRole("button", { name: "Save as order" }).click();
  await expect(page.getByText("Saved SO-000001")).toBeVisible();
  await page.getByRole("button", { name: "Quotes and orders" }).click();
  await checkPage(page);
  await page.getByRole("button", { name: "Load Q-000001" }).click();
  await expect(page.getByRole("heading", { name: "Basket · Q-000001" })).toBeVisible();
  await page.getByRole("button", { name: "Pay (F9)" }).click();
  await pay();
  await expect(receipt).toContainText("1000.00");
  await page.getByRole("button", { name: "New sale" }).click();

  // leaving a balance needs the manager, and keeps what was already taken
  await quickKey.click();
  await page.getByText("Customer and notes").click();
  await page.getByLabel("Customer name").fill("Ben");
  await page.getByRole("button", { name: "Pay (F9)" }).click();
  await page.getByLabel("Cash received").fill("400");
  await page.getByRole("button", { name: "Add payment" }).click();
  await page.getByRole("button", { name: "Leave 600.00 to pay later" }).click();
  await page.getByLabel("Manager's till PIN").fill("482913");
  await page.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByText("Still owed: 600.00")).toBeVisible();
  await page.getByRole("button", { name: "Leave 600.00 to pay later" }).click();
  await expect(receipt).toContainText("Balance due");
  await page.getByRole("button", { name: "New sale" }).click();

  await quickKey.click();
  await page.getByRole("button", { name: "Cancel basket" }).click();
  await dialog.getByLabel("Why is it cancelled?").fill("Wrong item");
  const sent = page.waitForResponse("**/pos/cancellations"); // "all sent" may still show the old state
  await dialog.getByRole("button", { name: "Cancel basket" }).click();
  await sent;
  await expect(page.getByText("Online · all sent")).toBeVisible();
  await checkPage(page);

  await signIn(page, owner);
  await expect(page.getByRole("heading", { level: 1, name: "Acme Traders" })).toBeVisible();
  await nav("Sales");
  await expect(page.getByRole("row")).toHaveCount(4);
  await page.getByLabel("Needs review only").check();
  await expect(page.getByText("Price differs")).toHaveCount(0); // the change was approved
  await page.getByLabel("Needs review only").uncheck();
  await page.getByRole("button", { name: /View MAIN-T1-1-00001/ }).click();
  await dialog.getByLabel("Buyer name").fill("Asha Traders Ltd");
  await dialog.getByRole("button", { name: "Issue invoice" }).click();
  await expect(dialog.locator("pre")).toContainText("INV-000001");
  await dialog.getByRole("button", { name: "Close" }).click();

  await page.getByRole("button", { name: "Quotes and orders" }).click();
  await expect(page.getByRole("row", { name: /Q-000001/ })).toContainText("converted");
  await page.getByRole("button", { name: "Cancel SO-000001" }).click();
  await expect(page.getByRole("row", { name: /SO-000001/ })).toContainText("cancelled");
  await checkPage(page);
  await page.getByRole("button", { name: "Cancelled baskets" }).click();
  await expect(page.getByRole("cell", { name: "Wrong item" })).toBeVisible();
  await checkPage(page);
});
