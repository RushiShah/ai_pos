import { contrastRatio } from "./contrast";

const base = {
  bg: "#F7F9F7",
  surface: "#FFFFFF",
  text: "#202923",
  textSecondary: "#5E6A63",
  border: "#E3EAE5",
  inputBorder: "#85918A",
  success: "#176B45",
  warning: "#8A5A0A",
  danger: "#B83232",
  dangerText: "#FFFFFF",
};

export const themes = {
  fresh: { ...base, primary: "#176B45", primaryStrong: "#125537", primaryText: "#FFFFFF",
    primarySoft: "#E8F5ED", link: "#176B45" },
  modern: { ...base, bg: "#FAF9F6", primary: "#0F6B3E", primaryStrong: "#0A4F2E", primaryText: "#FFFFFF",
    primarySoft: "#DDF1E5", link: "#0F6B3E" },
  orange: { ...base, bg: "#FBF9F7", border: "#EEE6DF", primary: "#F28C28", primaryStrong: "#E07D1A",
    primaryText: "#202923", primarySoft: "#FFF1E2", link: "#8A4B08" },
};

const night = {
  bg: "#121614",
  surface: "#1B211E",
  text: "#E8EEEA",
  textSecondary: "#A9B5AE",
  border: "#2E3833",
  inputBorder: "#6F7D76",
  success: "#6FD3A0",
  warning: "#E8B65A",
  danger: "#F28B8B",
  dangerText: "#2A0B0B",
};

export const darkThemes: Record<keyof typeof themes, (typeof themes)["fresh"]> = {
  fresh: { ...night, primary: "#5CC891", primaryStrong: "#7AD6A8", primaryText: "#08240F",
    primarySoft: "#1F3329", link: "#7AD6A8" },
  modern: { ...night, bg: "#14130F", primary: "#3FBF7F", primaryStrong: "#63CF99", primaryText: "#062012",
    primarySoft: "#1C3527", link: "#63CF99" },
  orange: { ...night, bg: "#17130F", border: "#3A312A", primary: "#F59E42", primaryStrong: "#FFB366",
    primaryText: "#202923", primarySoft: "#3A2A1A", link: "#FFB366" },
};

export type ThemeName = keyof typeof themes;
export type Theme = (typeof themes)["fresh"];

export function textPairs(c: Theme): [string, string, string][] {
  return [
    [c.primaryText, c.primary, "button"],
    [c.primaryText, c.primaryStrong, "button hover"],
    [c.text, c.bg, "text on page"],
    [c.text, c.surface, "text on surface"],
    [c.text, c.primarySoft, "text on selection"],
    [c.textSecondary, c.bg, "secondary on page"],
    [c.textSecondary, c.surface, "secondary on surface"],
    [c.link, c.surface, "link"],
    [c.link, c.primarySoft, "selected link"],
    [c.success, c.surface, "success"],
    [c.warning, c.surface, "warning"],
    [c.danger, c.surface, "danger"],
    [c.dangerText, c.danger, "danger button"],
  ];
}

/** CSS variables for a theme, with the tenant's accent when white text on it is readable. */
export function variables(name: ThemeName, accent?: string, mode: Appearance = "light"): Record<string, string> {
  const set = mode === "dark" ? darkThemes : themes;
  let theme: Theme = set[name] ?? set.fresh;
  if (accent && contrastRatio(accent, "#FFFFFF") >= 4.5) {
    theme = { ...theme, primary: accent, primaryStrong: accent, primaryText: "#FFFFFF" };
  }
  return Object.fromEntries(
    Object.entries(theme).map(([k, v]) => [`--${k.replace(/[A-Z]/g, (m) => `-${m.toLowerCase()}`)}`, v]),
  );
}

export type Appearance = "light" | "dark";
const KEY = "pos.appearance";
let shown: [ThemeName, string | undefined] = ["fresh", undefined];

/** Light or dark is a choice about this screen, not about the business, so it stays on the device. */
export function appearance(): Appearance {
  try {
    return localStorage.getItem(KEY) === "dark" ? "dark" : "light";
  } catch {
    return "light"; // storage switched off
  }
}

export function setAppearance(mode: Appearance): void {
  try {
    localStorage.setItem(KEY, mode);
  } catch {
    // storage switched off: nothing to remember it in
  }
  applyTheme(...shown);
}

export function applyTheme(name: ThemeName, accent?: string): void {
  shown = [name, accent];
  const mode = appearance();
  for (const [key, value] of Object.entries(variables(name, accent, mode))) {
    document.documentElement.style.setProperty(key, value);
  }
  document.documentElement.style.colorScheme = mode;
}
