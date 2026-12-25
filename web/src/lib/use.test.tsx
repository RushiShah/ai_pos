import { renderHook, waitFor, act } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { api } from "./api";
import { useData } from "./use";

vi.mock("./api", () => ({ api: vi.fn(), ApiError: class extends Error {} }));

describe("useData", () => {
  it("ignores a reply for a path it has moved on from", async () => {
    const replies: Record<string, (value: unknown) => void> = {};
    vi.mocked(api).mockImplementation((path: string) => new Promise((done) => { replies[path] = done; }) as any);
    const hook = renderHook(({ path }) => useData(path), { initialProps: { path: "/all" } });
    hook.rerender({ path: "/flagged" });
    await act(async () => replies["/flagged"]("few"));
    await act(async () => replies["/all"]("everything"));
    await waitFor(() => expect(hook.result.current.data).toBe("few"));
  });
});
