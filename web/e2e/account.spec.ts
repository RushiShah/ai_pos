import { expect, test } from "@playwright/test";
import { checkPage, clearLimits, emailedLink, PASSWORD, signIn, signUp } from "./helpers";

test.beforeEach(clearLimits);

test("sign up reaches the dashboard", async ({ page }) => {
  await page.goto("/signup");
  await checkPage(page);
  await signUp(page);
  await checkPage(page);
});

test("wrong password shows a message", async ({ page }) => {
  await signIn(page, "nobody@example.com", "wrong wrong wrong");
  await expect(page.getByText("Email or password is incorrect")).toBeVisible();
  await checkPage(page);
});

test("password reset through the simulated email", async ({ page, context }) => {
  const email = await signUp(page);
  await context.clearCookies();
  await page.goto("/forgot-password");
  await checkPage(page);
  await page.getByLabel("Email").fill(email);
  await page.getByRole("button", { name: "Send reset link" }).click();
  await expect(page.getByText("reset link is on its way")).toBeVisible();
  await page.goto(await emailedLink(page, email));
  await page.getByLabel("New password").fill(`${PASSWORD} two`);
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("You can sign in now")).toBeVisible();
  await signIn(page, email, `${PASSWORD} two`);
  await expect(page.getByRole("heading", { level: 1, name: "Acme Traders" })).toBeVisible();
});

