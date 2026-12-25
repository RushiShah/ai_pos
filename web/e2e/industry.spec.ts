import { expect, test } from "@playwright/test";
import { checkPage, clearLimits, signUp } from "./helpers";

test.beforeEach(clearLimits);

test("a stay is booked and checked out, portals open, consigned goods are listed", async ({ page, browser }) => {
  test.setTimeout(180_000);
  await signUp(page);
  const nav = (name: string) => page.getByRole("navigation").getByRole("link", { name, exact: true }).click();
  const me = await (await page.request.get("/api/v1/auth/me")).json();
  const headers = { "X-CSRF-Token": me.csrf_token };
  const post = async (path: string, data: object) => {
    const response = await page.request.post(`/api/v1${path}`, { headers, data });
    expect(response.ok(), await response.text()).toBeTruthy();
    return response.json();
  };
  await post("/customers", { name: "Duka Ltd" });
  await post("/suppliers", { name: "Mill Co" });
  await post("/products", { name: "Night, double", price: "5000", type: "service" });
  await post("/products", { name: "Laundry", price: "200", type: "service" });
  await post("/products", { name: "Flour", price: "100" });
  for (const key of ["hospitality", "wholesale"]) await post(`/modules/${key}/activate`, {});

  await page.goto("/hotel");
  await page.getByRole("button", { name: "Rooms", exact: true }).click();
  await page.getByLabel("Name of the room type").fill("Double");
  await page.getByLabel("Charged per night as").selectOption({ label: "Night, double" });
  await page.getByRole("button", { name: "Add room type" }).click();
  await page.getByLabel("Room number").fill("101");
  await page.getByRole("button", { name: "Add room", exact: true }).click();
  await expect(page.getByRole("cell", { name: "101", exact: true })).toBeVisible();
  await checkPage(page);

  await page.getByRole("button", { name: "Bookings", exact: true }).click();
  const today = new Date().toISOString().slice(0, 10);
  const later = new Date(Date.now() + 2 * 86400000).toISOString().slice(0, 10);
  await page.getByLabel("Arrives").fill(today);
  await page.getByLabel("Leaves").fill(later);
  await page.getByLabel("Guest").selectOption({ label: "Duka Ltd" });
  await page.getByLabel("Room type").selectOption({ index: 1 });
  await page.getByRole("button", { name: "Book stay" }).click();
  await page.getByRole("button", { name: "Open ST-00001" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Room").selectOption({ label: "101" });
  await dialog.getByRole("button", { name: "Check in" }).click();
  await dialog.getByLabel("Item").selectOption({ label: "Laundry" });
  await dialog.getByRole("button", { name: "Add to bill" }).click();
  await expect(dialog.getByRole("list", { name: "Charges" })).toContainText("Laundry");
  await checkPage(page);
  await dialog.getByRole("button", { name: "Check out" }).click();
  await expect(dialog.getByText("waiting at the till")).toBeVisible();
  await dialog.getByRole("button", { name: "Close" }).click();

  // a supplier sees their own page from a private link
  await page.goto("/purchasing");
  await page.getByRole("button", { name: "Suppliers", exact: true }).click();
  await page.getByRole("button", { name: "View Mill Co" }).click();
  await dialog.getByLabel("Goods of theirs we hold").selectOption({ label: "Flour" });
  await dialog.getByRole("button", { name: "Mark as theirs" }).click();
  await expect(dialog.getByText("Nothing new has sold")).toBeVisible();
  await dialog.getByRole("button", { name: "Make a private link" }).click();
  const theirs = await dialog.getByLabel("Private link").inputValue();

  await page.goto("/customers");
  await page.getByRole("button", { name: "Open Duka Ltd" }).click();
  await dialog.getByRole("button", { name: "Make a private link" }).click();
  const link = await dialog.getByLabel("Private link").inputValue();

  const guest = await (await browser.newContext()).newPage();
  await guest.goto(theirs);
  await expect(guest.getByRole("heading", { name: "Mill Co" })).toBeVisible();
  await expect(guest.getByRole("heading", { name: "Orders from us" })).toBeVisible();
  await checkPage(guest);

  await guest.goto(link);
  await guest.reload();
  await expect(guest.getByRole("heading", { name: "Duka Ltd" })).toBeVisible();
  await guest.getByLabel("Quantity of Flour").fill("3");
  await guest.getByRole("button", { name: "Place order" }).click();
  await expect(guest.getByRole("list", { name: "Your orders" })).toContainText("3 × Flour");
  await checkPage(guest);
});
