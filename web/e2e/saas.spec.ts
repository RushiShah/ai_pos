import { expect, test } from "@playwright/test";
import { execSync } from "node:child_process";
import { checkPage, clearLimits, signUp, unique } from "./helpers";

test.beforeEach(clearLimits);

const PASSWORD = "operator long password 1";

test("a plan, a country pack, another language and the operator console", async ({ page, browser }) => {
  test.setTimeout(180_000);
  await signUp(page);
  const business = `Shop ${Date.now()}`; // the console lists every business, so this one needs its own name
  const me = await (await page.request.get("/api/v1/auth/me")).json();
  await page.request.patch("/api/v1/tenant", { headers: { "X-CSRF-Token": me.csrf_token }, data: { name: business } });
  await page.reload();
  const nav = (name: string) => page.getByRole("navigation").getByRole("link", { name, exact: true }).click();

  await nav("Plan and billing");
  await expect(page.getByText("On trial")).toBeVisible();
  await page.getByLabel("Plan", { exact: true }).selectOption("growth");
  await page.getByLabel("Payment reference").fill("card-on-file");
  await page.getByRole("button", { name: "Choose plan" }).click();
  await expect(page.getByRole("heading", { name: "Growth plan" })).toBeVisible();
  await page.getByLabel("What should they look at?").fill("Please check my till");
  await page.getByRole("button", { name: "Allow support access" }).click();
  await expect(page.getByRole("button", { name: "Withdraw access" })).toBeVisible();
  await checkPage(page);

  await nav("Taxes");
  await expect(page.getByLabel("Country pack")).toHaveValue("KE");
  await page.getByRole("button", { name: "Apply this pack" }).click();
  await expect(page.getByRole("cell", { name: "VAT 16%", exact: true }).first()).toBeVisible();
  await checkPage(page);

  await page.getByLabel("Language").selectOption("ar");
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await expect(page.getByRole("link", { name: "المبيعات", exact: true })).toBeVisible();
  await checkPage(page);
  await page.getByLabel("Language").selectOption("en");

  const email = unique("ops");
  execSync(`${process.platform === "win32" ? ".venv\\Scripts\\python" : ".venv/bin/python"} -m app.platform.cli admin ${email}`,
    { cwd: "../backend", env: { ...process.env, APP_ENV: "development", OPERATOR_PASSWORD: PASSWORD } });
  const operator = await (await browser.newContext()).newPage();
  await operator.goto("/platform");
  await operator.getByLabel("Operator email").fill(email);
  await operator.getByLabel("Password").fill(PASSWORD);
  await operator.getByRole("button", { name: "Sign in" }).click();
  await operator.getByLabel("Find a business").fill(business);
  await expect(operator.getByRole("cell", { name: business, exact: true })).toBeVisible();
  await checkPage(operator);
  await operator.getByRole("button", { name: `Support view of ${business}` }).click();
  await expect(operator.getByText("Please check my till")).toBeVisible();
  for (const tab of ["Plans and switches", "Health", "Operator log"]) {
    await operator.getByRole("button", { name: tab }).click();
    await checkPage(operator);
  }
});
