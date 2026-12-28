/** The appearance: light, dark or the same as the computer, kept in the browser. */

export const THEMES = ["system", "light", "dark"] as const;
export type Theme = (typeof THEMES)[number];

const KEY = "undercover-theme";

/** The appearance this browser remembers, or the same as the computer. */
export function savedTheme(): Theme {
  const saved = localStorage.getItem(KEY);
  return THEMES.find((theme) => theme === saved) ?? "system";
}

/** Show an appearance: styles.css reads the attribute this sets. */
export function showTheme(theme: Theme): void {
  document.documentElement.dataset.theme = theme;
}

/** Show an appearance and remember it. */
export function chooseTheme(theme: Theme): void {
  localStorage.setItem(KEY, theme);
  showTheme(theme);
}
