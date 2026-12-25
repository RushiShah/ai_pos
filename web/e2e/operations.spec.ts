import { expect, test } from "@playwright/test";
import { execSync } from "node:child_process";
import { checkPage, clearLimits, PASSWORD, signUp, unique } from "./helpers";

test.beforeEach(clearLimits);

test("a business asks for help and the operator answers and posts a notice", async ({ page, browser }) => {
  test.setTimeout(150_000);
  const operator = unique("ops");
  const python = process.platform === "win32" ? ".venv\\Scripts\\python" : ".venv/bin/python";
  execSync(`${python} -m app.platform.cli admin ${operator}`,
    { cwd: "../backend", env: { ...process.env, APP_ENV: "development", OPERATOR_PASSWORD: PASSWORD } });

  await signUp(page);
  const nav = (name: string) => page.getByRole("navigation").getByRole("link", { name, exact: true }).click();
  await nav("Help");
  await page.getByLabel("What is it about?").fill("Receipt printer");
  await page.getByLabel("Tell us what happened").fill("It will not print");
  await page.getByRole("button", { name: "Ask for help" }).click();
  await expect(page.getByRole("heading", { name: "Receipt printer" })).toBeVisible();
  await checkPage(page);

  const console_ = await (await browser.newContext()).newPage();
  await console_.goto("/platform");
  await console_.getByLabel("Operator email").fill(operator);
  await console_.getByLabel("Password").fill(PASSWORD);
  await console_.getByRole("button", { name: "Sign in" }).click();
  await console_.getByRole("button", { name: "Support", exact: true }).click();
  const answer = console_.getByRole("form", { name: "Receipt printer" }).last();
  await answer.getByLabel("Reply").fill("Check the paper");
  await answer.getByRole("button", { name: "Send reply" }).click();
  await console_.getByRole("button", { name: "Settings", exact: true }).click();
  await console_.getByLabel("Notice shown to every business").fill("Maintenance on Sunday");
  await console_.getByRole("button", { name: "Save settings" }).click();
  await expect(console_.getByText("Saved", { exact: true })).toBeVisible();
  await checkPage(console_);

  await page.reload();
  await expect(page.getByText("Check the paper")).toBeVisible();
  await expect(page.getByText("Maintenance on Sunday")).toBeVisible();

  await nav("Integrations");
  await page.getByLabel("Key name").fill("Shop");
  await page.getByLabel("Read products, prices and availability").check();
  await page.getByRole("button", { name: "Create key" }).click();
  await page.getByRole("button", { name: "Use of Shop" }).click();
  await expect(page.getByText("No calls yet")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Not delivered" })).toBeVisible();
  await checkPage(page);

  // the notice is taken down again, so it does not follow other tests around
  await console_.getByLabel("Notice shown to every business").fill("");
  await console_.getByRole("button", { name: "Save settings" }).click();
});
