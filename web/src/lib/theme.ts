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
};

export const themes = {
  fresh: { ...base, primary: "#176B45", primaryStrong: "#125537", primaryText: "#FFFFFF",
    primarySoft: "#E8F5ED", link: "#176B45" },
  modern: { ...base, bg: "#FAF9F6", primary: "#0F6B3E", primaryStrong: "#0A4F2E", primaryText: "#FFFFFF",
    primarySoft: "#DDF1E5", link: "#0F6B3E" },
  orange: { ...base, bg: "#FBF9F7", border: "#EEE6DF", primary: "#F28C28", primaryStrong: "#E07D1A",
    primaryText: "#202923", primarySoft: "#FFF1E2", link: "#8A4B08" },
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
    ["#FFFFFF", c.danger, "danger button"],
  ];
}

/** CSS variables for a theme, with the tenant's accent when white text on it is readable. */
export function variables(name: ThemeName, accent?: string): Record<string, string> {
  let theme: Theme = themes[name] ?? themes.fresh;
  if (accent && contrastRatio(accent, "#FFFFFF") >= 4.5) {
    theme = { ...theme, primary: accent, primaryStrong: accent, primaryText: "#FFFFFF" };
  }
  return Object.fromEntries(
    Object.entries(theme).map(([k, v]) => [`--${k.replace(/[A-Z]/g, (m) => `-${m.toLowerCase()}`)}`, v]),
  );
}

export function applyTheme(name: ThemeName, accent?: string): void {
  for (const [key, value] of Object.entries(variables(name, accent))) {
    document.documentElement.style.setProperty(key, value);
  }
}
