import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";
import { DataTable } from "./DataTable";
import { Field } from "./Field";

afterEach(cleanup);
const columns = [{ key: "name", header: "Name" }];

describe("DataTable", () => {
  it("shows loading, error and empty states", () => {
    const { rerender } = render(<DataTable columns={columns} rows={undefined} caption="People" />);
    expect(screen.getByRole("status").textContent).toContain("Loading");
    rerender(<DataTable columns={columns} rows={undefined} error="Broke" caption="People" />);
    expect(screen.getByRole("alert").textContent).toContain("Broke");
    rerender(<DataTable columns={columns} rows={[]} caption="People" />);
    expect(screen.getByText("Nothing here yet")).toBeTruthy();
  });

  it("sorts and pages", async () => {
    const rows = Array.from({ length: 25 }, (_, i) => ({ id: String(i), name: `n${String(i).padStart(2, "0")}` }));
    render(<DataTable columns={columns} rows={rows} caption="People" />);
    expect(screen.getAllByRole("row")).toHaveLength(21);
    await userEvent.click(screen.getByRole("button", { name: /Name/ }));
    await userEvent.click(screen.getByRole("button", { name: /Name/ }));
    expect(screen.getAllByRole("row")[1].textContent).toBe("n24");
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByText("Page 2 of 2")).toBeTruthy();
  });
});

describe("Field", () => {
  it("ties its label and error to the input", () => {
    render(<Field label="Email" error="Required" />);
    const input = screen.getByLabelText("Email");
    expect(input.getAttribute("aria-invalid")).toBe("true");
    expect(document.getElementById(input.getAttribute("aria-describedby")!)?.textContent).toBe("Required");
  });
});
