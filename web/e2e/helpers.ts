import AxeBuilder from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";
import { execSync } from "node:child_process";

export const PASSWORD = "correct horse battery";
export const unique = (name: string) => `${name}-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.com`;

/** Sign-up and reset are rate limited per address; every test comes from the same one. */
export const clearLimits = () => execSync("docker compose exec -T redis redis-cli -n 0 flushdb", { cwd: ".." });

export async function signUp(page: Page, email = unique("owner")) {
  await page.goto("/signup");
  await page.getByLabel("Business name").fill("Acme Traders");
  await page.getByLabel("Your name").fill("Olive Owner");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByLabel("Country").selectOption("KE");
  await page.getByLabel("Currency").selectOption("KES");
  await page.getByLabel("Time zone").selectOption("Africa/Nairobi");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Acme Traders" })).toBeVisible();
  return email;
}

export async function signIn(page: Page, email: string, password = PASSWORD) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
}

export async function emailedLink(page: Page, to: string): Promise<string> {
  let link = "";
  await expect.poll(async () => {
    const mail = await (await page.request.get("/api/v1/dev/outbox")).json();
    link = mail.find((m: any) => m.to === to)?.body.match(/https?:\/\/\S+/)?.[0] ?? "";
    return link;
  }).not.toBe("");
  return link.replace("http://localhost:3000", "");
}

/** A till asks for an opening float before the first sale. */
export async function openShift(page: Page, float = "0") {
  await page.getByLabel("Opening float").fill(float);
  await page.getByRole("button", { name: "Open shift" }).click();
  await expect(page.getByLabel("Scan or search (F2)")).toBeVisible();
}

/** No serious accessibility problems, and nothing forces sideways scrolling on a phone. */
export async function checkPage(page: Page) {
  await page.waitForLoadState("networkidle");
  const { violations } = await new AxeBuilder({ page }).analyze();
  expect(violations.filter((v) => v.impact === "serious" || v.impact === "critical")).toEqual([]);
  const size = page.viewportSize()!;
  await page.setViewportSize({ width: 390, height: 800 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.setViewportSize(size);
}
