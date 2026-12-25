import { afterEach, describe, expect, it } from "vitest";
import { setLanguage, t, tr } from "./i18n";
import { DICTIONARIES } from "./languages";

afterEach(() => setLanguage("en"));

describe("languages", () => {
  it("translates the menu and till, and falls back to English", () => {
    setLanguage("es");
    expect(t("nav.sales")).toBe("Ventas");
    expect(tr("Pay (F9)")).toBe("Cobrar (F9)");
    expect(tr("Something not translated")).toBe("Something not translated");
  });

  it("covers the same phrases in every language", () => {
    const keys = Object.keys(DICTIONARIES.es).sort();
    for (const words of Object.values(DICTIONARIES)) {
      expect(Object.keys(words).sort()).toEqual(keys);
      expect(Object.values(words).every(Boolean)).toBe(true);
    }
  });
});
