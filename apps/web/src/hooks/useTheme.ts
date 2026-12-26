import { useEffect } from "react";
import { create } from "zustand";

export type ThemeMode = "light" | "dark";

const STORAGE_KEY = "sentinel-theme";

function readInitialTheme(): ThemeMode {
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    if (saved === "dark" || saved === "light") {
      return saved;
    }
  } catch {
    // Ignore storage errors (jsdom/SSR/private mode).
  }
  return "light";
}

function applyThemeToDom(theme: ThemeMode): void {
  try {
    document.documentElement.setAttribute("data-theme", theme);
  } catch {
    // Ignore DOM errors during non-browser import.
  }
}

function persistTheme(theme: ThemeMode): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, theme);
  } catch {
    // Ignore storage errors.
  }
}

interface ThemeStore {
  theme: ThemeMode;
  setTheme: (theme: ThemeMode) => void;
  toggleTheme: () => void;
}

const initialTheme = readInitialTheme();
applyThemeToDom(initialTheme);

export const useThemeStore = create<ThemeStore>((set) => ({
  theme: initialTheme,
  setTheme: (theme) => {
    applyThemeToDom(theme);
    persistTheme(theme);
    set({ theme });
  },
  toggleTheme: () =>
    set((state) => {
      const next: ThemeMode = state.theme === "light" ? "dark" : "light";
      applyThemeToDom(next);
      persistTheme(next);
      return { theme: next };
    }),
}));

export function useTheme() {
  const theme = useThemeStore((s) => s.theme);
  const setTheme = useThemeStore((s) => s.setTheme);
  const toggleTheme = useThemeStore((s) => s.toggleTheme);

  useEffect(() => {
    applyThemeToDom(theme);
  }, [theme]);

  return { theme, setTheme, toggleTheme };
}
