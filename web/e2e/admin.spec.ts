import { expect, test } from "@playwright/test";
import { checkPage, clearLimits, emailedLink, PASSWORD, signIn, signUp, unique } from "./helpers";

test.beforeEach(clearLimits);

test("owner sets up a branch and a manager who sees only that branch", async ({ page, browser }) => {
  await signUp(page);
  await page.getByRole("link", { name: "Organisation" }).click();
  await page.getByRole("button", { name: "Add branch" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Name").fill("Harbour");
  await dialog.getByLabel("Code").fill("HBR");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("cell", { name: "Harbour", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Add register" }).click();
  await dialog.getByLabel("Branch").selectOption({ label: "Harbour" });
  await dialog.getByLabel("Name").fill("Quay till");
  await dialog.getByLabel("Code").fill("Q1");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("cell", { name: "Quay till", exact: true })).toBeVisible();

  const email = unique("manager");
  await page.getByRole("link", { name: "Users" }).click();
  await page.getByRole("button", { name: "Invite user" }).click();
  await dialog.getByLabel("Name").fill("Mara Manager");
  await dialog.getByLabel("Email").fill(email);
  await dialog.getByLabel("Role").selectOption({ label: "Branch Manager" });
  await dialog.getByLabel("Where").selectOption({ label: "Branch: Harbour" });
  await dialog.getByRole("button", { name: "Send invitation" }).click();
  await expect(page.getByRole("cell", { name: email, exact: true })).toBeVisible();

  const other = await (await browser.newContext()).newPage();
  await other.goto(await emailedLink(page, email));
  await other.getByLabel("New password").fill(PASSWORD);
  await other.getByRole("button", { name: "Save" }).click();
  await expect(other.getByText("You can sign in now")).toBeVisible();
  await signIn(other, email);
  await expect(other.getByRole("link", { name: "Organisation" })).toBeVisible();
  await expect(other.getByRole("link", { name: "Modules" })).toHaveCount(0);
  await other.getByRole("link", { name: "Organisation" }).click();
  await expect(other.getByRole("cell", { name: "Quay till", exact: true })).toBeVisible();
  await expect(other.getByRole("cell", { name: "Main branch", exact: true })).toHaveCount(0);

  await page.getByRole("link", { name: "Audit log" }).click();
  await expect(page.getByRole("cell", { name: "user.invite", exact: true })).toBeVisible();
});

test("theme choice persists and dialogs close with Escape", async ({ page }) => {
  await signUp(page);
  await page.getByRole("link", { name: "Settings" }).click();
  await page.getByLabel("Theme").selectOption("orange");
  await page.getByRole("button", { name: "Save appearance" }).click();
  await expect(page.getByText("Saved")).toBeVisible();
  await page.reload();
  await expect.poll(() => page.evaluate(() =>
    document.documentElement.style.getPropertyValue("--primary"))).toBe("#F28C28");
  await checkPage(page);
  await page.getByRole("link", { name: "Organisation" }).click();
  await page.getByRole("button", { name: "Add branch" }).click();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
});

test("every screen is accessible and fits a phone", async ({ page }) => {
  await signUp(page);
  for (const path of ["/", "/organisation", "/users", "/roles", "/approvals", "/settings", "/modules",
                      "/audit", "/account/security"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await checkPage(page);
  }
  await page.goto("/users");
  await page.getByRole("link", { name: "Olive Owner" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Olive Owner" })).toBeVisible();
  await checkPage(page);
});

