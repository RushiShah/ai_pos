import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, setCsrf } from "./api";
import { contrastRatio } from "./contrast";
import { t } from "./i18n";
import { appearance, applyTheme, darkThemes, setAppearance, textPairs, themes, variables } from "./theme";

describe("themes", () => {
  it.each(Object.keys(themes))("%s keeps every text pair at 4.5:1", (name) => {
    for (const [fg, bg, label] of textPairs(themes[name as keyof typeof themes])) {
      expect(contrastRatio(fg, bg), label).toBeGreaterThanOrEqual(4.5);
    }
  });

  it("uses a tenant accent only when white text stays readable", () => {
    expect(variables("fresh", "#1D4ED8")["--primary"]).toBe("#1D4ED8");
    expect(variables("fresh", "#F28C28")["--primary"]).toBe(themes.fresh.primary);
  });

  it.each(Object.keys(darkThemes))("dark %s keeps every text pair at 4.5:1", (name) => {
    for (const [fg, bg, label] of textPairs(darkThemes[name as keyof typeof darkThemes])) {
      expect(contrastRatio(fg, bg), label).toBeGreaterThanOrEqual(4.5);
    }
  });

  it("is light until this device chooses dark, and remembers the choice", () => {
    applyTheme("fresh");
    expect(appearance()).toBe("light");
    expect(document.documentElement.style.getPropertyValue("--surface")).toBe(themes.fresh.surface);
    setAppearance("dark");
    expect(document.documentElement.style.getPropertyValue("--surface")).toBe(darkThemes.fresh.surface);
    expect(document.documentElement.style.colorScheme).toBe("dark");
    applyTheme("orange"); // another screen loading keeps the choice
    expect(document.documentElement.style.getPropertyValue("--surface")).toBe(darkThemes.orange.surface);
    setAppearance("light");
    expect(document.documentElement.style.getPropertyValue("--surface")).toBe(themes.orange.surface);
  });
});

describe("api", () => {
  afterEach(() => vi.unstubAllGlobals());

  const reply = (status: number, body: unknown) =>
    vi.fn().mockImplementation(async () => new Response(body === null ? null : JSON.stringify(body), { status }));

  it("sends the CSRF token on changes only", async () => {
    const fetch = reply(200, {});
    vi.stubGlobal("fetch", fetch);
    setCsrf("abc");
    await api("/branches");
    await api("/branches", { body: { name: "x" } });
    expect(fetch.mock.calls[0][1].headers["X-CSRF-Token"]).toBeUndefined();
    expect(fetch.mock.calls[1][1]).toMatchObject({ method: "POST", body: '{"name":"x"}' });
    expect(fetch.mock.calls[1][1].headers["X-CSRF-Token"]).toBe("abc");
    expect(fetch.mock.calls[1][0]).toBe("/api/v1/branches");
  });

  it("turns the error shape into ApiError", async () => {
    vi.stubGlobal("fetch", reply(409, { error: { code: "email_taken", message: "Taken", details: null } }));
    await expect(api("/x")).rejects.toMatchObject({ status: 409, code: "email_taken", message: "Taken" });
  });

  it("copes with empty and non-JSON replies", async () => {
    vi.stubGlobal("fetch", reply(204, null));
    await expect(api("/x", { method: "POST" })).resolves.toBeUndefined();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("<html>", { status: 502 })));
    await expect(api("/x")).rejects.toMatchObject({ status: 502, code: "server_error" });
  });
});

describe("t", () => {
  it("fills parameters and falls back to the key", () => {
    expect(t("table.pageOf", { page: 2, total: 5 })).toBe("Page 2 of 5");
    expect(t("missing.key" as never)).toBe("missing.key");
  });
});


