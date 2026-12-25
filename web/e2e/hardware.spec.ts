import { expect, test } from "@playwright/test";
import { checkPage, clearLimits, openShift, PASSWORD, signUp } from "./helpers";

test.beforeEach(clearLimits);

test("devices are set up and tested, then the till prints, opens the drawer and shows the customer", async ({ page, context }) => {
  test.setTimeout(180_000);
  await signUp(page);
  const me = await (await page.request.get("/api/v1/auth/me")).json();
  const headers = { "X-CSRF-Token": me.csrf_token };
  const branch = (await (await page.request.get("/api/v1/branches")).json())[0].id;
  await page.request.post("/api/v1/registers", { headers, data: { branch_id: branch, name: "Till 1", code: "T1" } });
  await page.request.post("/api/v1/products",
    { headers, data: { name: "Lamp", price: "1000", barcodes: ["111"], track_stock: false } });
  const nav = (name: string) => page.getByRole("navigation").getByRole("link", { name, exact: true }).click();

  await nav("Devices");
  const add = async (kind: string, name: string) => {
    await page.getByLabel("Kind of device").selectOption(kind);
    await page.getByLabel("Name for it").fill(name);
    await page.getByRole("button", { name: "Add device" }).click();
    await expect(page.getByRole("cell", { name, exact: true })).toBeVisible();
  };
  await add("printer", "Front printer");
  await add("cash_drawer", "Front drawer");
  await add("customer_display", "Second screen");

  await page.getByLabel("How Front printer behaves").selectOption("paper_out");
  await page.getByRole("button", { name: "Test Front printer" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Out of paper" })).toBeVisible();
  await page.getByLabel("How Front printer behaves").selectOption("ok");
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("status")).toContainText("Done");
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

  const display = await context.newPage();
  await display.goto("/display");
  await page.bringToFront();
  await page.getByLabel("Scan or search (F2)").fill("111");
  await page.keyboard.press("Enter");
  await expect(display.getByText("1 × Lamp")).toBeVisible();
  await checkPage(display);

  await page.getByRole("button", { name: "Pay (F9)" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Complete sale" }).click();
  await expect(page.getByText("Cash drawer opened (simulated)")).toBeVisible();
  await page.getByRole("button", { name: "Print on receipt printer" }).click();
  await expect(page.getByText("Sent to the receipt printer (simulated)")).toBeVisible();
  await page.getByRole("button", { name: "New sale" }).click();

  await page.getByRole("button", { name: "Open drawer" }).click();
  await page.getByRole("dialog").getByLabel("Why is it being opened?").fill("Change for the float");
  await page.getByRole("dialog").getByRole("button", { name: "Open it" }).click();
  await expect(page.getByRole("dialog").getByRole("status")).toContainText("Cash drawer opened");
});
