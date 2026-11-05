// Appearance: light / dark / system and the accent colour, kept per browser.
export type Mode = "light" | "dark" | "system";
export type Accent = "orange" | "blue";
const get = (k: string, d: string) => { try { return localStorage.getItem(k) || d; } catch { return d; } };
const put = (k: string, v: string) => { try { localStorage.setItem(k, v); } catch { /* private mode */ } };

export const theme = {
  mode: () => get("tt_mode", "light") as Mode,
  accent: () => (get("tt_acc", "orange") === "blue" ? "blue" : "orange") as Accent,
  resolved: (): "light" | "dark" => {
    const m = theme.mode();
    return m === "system" ? (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light") : m;
  },
  apply() {
    const el = document.documentElement;
    el.dataset.theme = theme.resolved();
    el.dataset.acc = theme.accent();
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", el.dataset.theme === "dark" ? "#0b0c10" : "#f2f3f7");
    window.dispatchEvent(new Event("themechange"));
  },
  setMode(m: Mode) { put("tt_mode", m); theme.apply(); },
  setAccent(a: Accent) { put("tt_acc", a); theme.apply(); },
};
if (typeof window !== "undefined") {
  matchMedia("(prefers-color-scheme: dark)").addEventListener?.("change", () => theme.mode() === "system" && theme.apply());
}
