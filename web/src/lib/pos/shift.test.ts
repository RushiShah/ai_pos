import { describe, expect, it } from "vitest";
import { adopt } from "./shift";

const mine = { id: "a", opened_at: "", opening_float: "1" };
const theirs = { id: "b", opened_at: "", opening_float: "2" };

describe("which shift the till is in", () => {
  it("takes the server's answer once everything has been sent", () => {
    expect(adopt(theirs, mine, [])).toEqual(theirs);
    expect(adopt(null, mine, [{ id: "s", body: {} }])).toBeNull(); // closed from the office
  });
  it("keeps its own while an opening or closing is still waiting to be sent", () => {
    expect(adopt(null, mine, [{ id: "o", body: {}, kind: "shift_open" }])).toEqual(mine);
    expect(adopt(theirs, null, [{ id: "c", body: {}, kind: "shift_close" }])).toBeNull();
  });
});
