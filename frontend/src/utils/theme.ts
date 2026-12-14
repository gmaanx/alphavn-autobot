import { useCallback, useEffect, useState } from "react";

export type ResolvedTheme = "light" | "dark";

function readSystemTheme(): ResolvedTheme {
  if (typeof window === "undefined" || !window.matchMedia) {
    return "light";
  }
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function readInitialTheme(): ResolvedTheme {
  try {
    const saved = window.localStorage.getItem("color-scheme");
    if (saved === "light" || saved === "dark") {
      return saved;
    }
  } catch {
    return readSystemTheme();
  }
  return readSystemTheme();
}

function applyThemeToDom(resolved: ResolvedTheme, storedOverride: ResolvedTheme | null): void {
  const meta = document.querySelector('meta[name="color-scheme"]');
  if (meta) {
    meta.setAttribute("content", storedOverride ?? "light dark");
  }
  document.documentElement.dataset.theme = resolved;
  const themeMeta = document.querySelector('meta[name="theme-color"]');
  if (themeMeta) {
    themeMeta.setAttribute("content", resolved === "dark" ? "#151918" : "#ffffff");
  }
}

export function useThemeMode(): { theme: ResolvedTheme; toggleTheme: () => void } {
  const [theme, setTheme] = useState<ResolvedTheme>(readInitialTheme);

  useEffect(() => {
    let saved: ResolvedTheme | null = null;
    try {
      const raw = window.localStorage.getItem("color-scheme");
      if (raw === "light" || raw === "dark") {
        saved = raw;
      }
    } catch {
      saved = null;
    }
    applyThemeToDom(saved ?? readSystemTheme(), saved);

    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const handleMediaChange = () => {
      try {
        const cur = window.localStorage.getItem("color-scheme");
        if (cur === "light" || cur === "dark") {
          return;
        }
      } catch {
        return;
      }
      const next = mq.matches ? "dark" : "light";
      setTheme(next);
      applyThemeToDom(next, null);
    };

    const handleCustomSync = () => {
      const attr = document.documentElement.dataset.theme;
      if (attr === "dark" || attr === "light") {
        setTheme(attr);
      }
    };

    mq.addEventListener("change", handleMediaChange);
    window.addEventListener("alphavn-theme-change", handleCustomSync);
    return () => {
      mq.removeEventListener("change", handleMediaChange);
      window.removeEventListener("alphavn-theme-change", handleCustomSync);
    };
  }, []);

  const toggleTheme = useCallback(() => {
    const current = document.documentElement.dataset.theme === "dark" ? "dark" : "light";
    const target: ResolvedTheme = current === "dark" ? "light" : "dark";
    const sys = readSystemTheme();
    try {
      if (target === sys) {
        window.localStorage.removeItem("color-scheme");
        applyThemeToDom(target, null);
      } else {
        window.localStorage.setItem("color-scheme", target);
        applyThemeToDom(target, target);
      }
    } catch {
      applyThemeToDom(target, target);
    }
    setTheme(target);
    window.dispatchEvent(new Event("alphavn-theme-change"));
  }, []);

  return { theme, toggleTheme };
}
