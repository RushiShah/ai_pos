import { expect, test } from "@playwright/test";
import { checkPage, clearLimits, emailedLink, PASSWORD, signIn, signUp, unique } from "./helpers";

test.beforeEach(clearLimits);

test("tax, product, price list, stock and import", async ({ page }) => {
  await signUp(page);
  const dialog = page.getByRole("dialog");
  const nav = (name: string) => page.getByRole("navigation").getByRole("link", { name, exact: true }).click();

  await nav("Taxes");
  await page.getByRole("button", { name: "Add tax category" }).click();
  await dialog.getByLabel("Name").fill("Standard");
  await dialog.getByLabel("Taxes").fill("VAT: 16");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("cell", { name: "VAT 16%" })).toBeVisible();
  await page.getByLabel("Prices include tax").selectOption("yes");
  await page.getByRole("button", { name: "Save tax rules" }).click();
  await expect(page.getByText("Saved", { exact: true })).toBeVisible();
  await checkPage(page);

  await nav("Products");
  await page.getByRole("button", { name: "Add product" }).click();
  await dialog.getByLabel("Name", { exact: true }).fill("Cola 500ml");
  await dialog.getByLabel("SKU").fill("COLA");
  await dialog.getByLabel("Barcodes").fill("5000112");
  await dialog.getByLabel("Selling price").fill("80");
  await dialog.getByLabel("Cost price").fill("50");
  await dialog.getByLabel("Tax category").selectOption({ label: "Standard" });
  await checkPage(page);
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog).toHaveCount(0);
  await page.getByLabel("Search").fill("5000112");
  await page.getByRole("button", { name: "Find" }).click();
  await expect(page.getByRole("cell", { name: "Cola 500ml", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Edit Cola 500ml" }).click();
  await dialog.getByLabel("Selling price").fill("85");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("cell", { name: "85.00", exact: true })).toBeVisible();
  await checkPage(page);

  await nav("Price lists");
  await page.getByRole("button", { name: "Add price list" }).click();
  await dialog.getByLabel("Name").fill("Trade");
  await dialog.getByLabel("Customer group").fill("trade");
  await dialog.getByRole("button", { name: "Save" }).click();
  await page.getByRole("button", { name: "Prices for Trade" }).click();
  await dialog.getByRole("button", { name: "Add line" }).click();
  await dialog.getByLabel("Product 1").selectOption({ label: "Cola 500ml (COLA)" });
  await dialog.getByLabel("Price 1").fill("70");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("cell", { name: "1 price" })).toBeVisible();
  await checkPage(page);

  await nav("Stock");
  await page.getByRole("button", { name: "Record movement" }).click();
  await dialog.getByLabel("Product").selectOption({ label: "Cola 500ml (COLA)" });
  await dialog.getByLabel("Quantity").fill("10");
  await dialog.getByLabel("Reason").fill("Opening stock");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("cell", { name: "10.000" }).first()).toBeVisible();
  await page.getByRole("button", { name: "Record movement" }).click();
  await dialog.getByLabel("What happened").selectOption("damage");
  await dialog.getByLabel("Quantity").fill("99");
  await dialog.getByLabel("Reason").fill("Dropped");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog.getByRole("alert")).toContainText("Not enough stock");
  await dialog.getByRole("button", { name: "Close" }).click();
  await checkPage(page);

  await nav("Products");
  await page.getByRole("button", { name: "Import" }).click();
  await dialog.getByLabel("CSV file").setInputFiles({
    name: "p.csv", mimeType: "text/csv", buffer: Buffer.from("sku,name,price\nB1,Bread,abc\n"),
  });
  await dialog.getByRole("button", { name: "Import products" }).click();
  await expect(dialog.getByRole("alert")).toContainText("Row 2");
  await dialog.getByLabel("CSV file").setInputFiles({
    name: "p.csv", mimeType: "text/csv", buffer: Buffer.from("sku,name,price\nB1,Bread,60\n"),
  });
  await dialog.getByRole("button", { name: "Import products" }).click();
  await expect(page.getByRole("cell", { name: "Bread", exact: true })).toBeVisible();
});

test("a branch manager is not offered catalog changes they cannot save", async ({ page, browser }) => {
  await signUp(page);
  const email = unique("manager");
  await page.getByRole("navigation").getByRole("link", { name: "Users" }).click();
  await page.getByRole("button", { name: "Invite user" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Name").fill("Mara");
  await dialog.getByLabel("Email").fill(email);
  await dialog.getByLabel("Role").selectOption({ label: "Branch Manager" });
  await dialog.getByLabel("Where").selectOption({ label: "Branch: Main branch" });
  await dialog.getByRole("button", { name: "Send invitation" }).click();
  await expect(page.getByRole("cell", { name: email, exact: true })).toBeVisible();

  const other = await (await browser.newContext()).newPage();
  await other.goto(await emailedLink(other, email));
  await other.getByLabel("New password").fill(PASSWORD);
  await other.getByRole("button", { name: "Save" }).click();
  await expect(other.getByText("You can sign in now")).toBeVisible();
  await signIn(other, email);
  await other.getByRole("link", { name: "Products", exact: true }).click();
  await expect(other.getByRole("button", { name: "Find" })).toBeVisible();
  await expect(other.getByRole("button", { name: "Add product" })).toHaveCount(0);
  await other.getByRole("link", { name: "Price lists" }).click();
  await expect(other.getByRole("button", { name: "Add price list" })).toHaveCount(0);
});

