import { beforeEach, describe, expect, it, vi } from "vitest";

const reversed: string[] = [];
let held: string[] = [];
let queued: any[] = [];
vi.mock("./device", () => ({ deviceApi: async (_: string, path: string) => void reversed.push(path.split("/")[3]) }));
vi.mock("./store", () => ({
  queue: { all: async () => queued },
  holds: { all: async () => held, drop: async (ids: string[]) => void (held = held.filter((h) => !ids.includes(h))) },
}));
const { releaseHolds } = await import("./holds");

beforeEach(() => {
  reversed.length = 0;
  held = ["gift", "card", "waiting"];
  queued = [{ body: { payments: [{ authorisation_id: "waiting" }] } }];
});

describe("giving holds back", () => {
  it("gives back only the hold that failed, never others on the same sale", async () => {
    await releaseHolds("t", ["card"]);
    expect(reversed).toEqual(["card"]);
    expect(held).toEqual(["gift", "waiting"]);
  });
  it("gives back everything no queued sale is waiting for", async () => {
    await releaseHolds("t");
    expect(reversed).toEqual(["gift", "card"]);
  });
});
