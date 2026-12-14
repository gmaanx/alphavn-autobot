import { useCallback, useEffect, useState } from "react";
import { flushSync } from "react-dom";
import { easeInk } from "./easing";

export type ResolvedTheme = "light" | "dark";

export interface ThemeToggleOrigin {
  x: number;
  y: number;
}

interface ViewTransitionLike {
  ready: Promise<void>;
  finished: Promise<void>;
  skipTransition?: () => void;
}

type DocumentWithVT = Document & {
  startViewTransition?: (cb: () => void) => ViewTransitionLike;
};

let activeTransition: ViewTransitionLike | null = null;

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

function buildInkBloomPolygon(
  w: number,
  h: number,
  ox: number,
  oy: number,
  progress: number,
  seeds: readonly [number, number, number, number, number, number],
  samples: number,
): string {
  const p = Math.max(0, Math.min(1, progress));
  const maxDist = Math.max(
    Math.hypot(ox, oy),
    Math.hypot(w - ox, oy),
    Math.hypot(ox, h - oy),
    Math.hypot(w - ox, h - oy),
  );
  const targetReach = maxDist + 190;
  const baseR = 10 * p + p * targetReach;
  const sweepBell = Math.pow(Math.sin(Math.PI * Math.min(1, p * 0.98)), 0.72);
  const endTaper = Math.max(0, 1 - Math.pow(p, 4.2));
  const plumeAmp = Math.min(baseR * 0.25, (18 + 118 * sweepBell) * endTaper);

  const [wA, wB, p1, p2, p3] = seeds;
  const stepAng = (Math.PI * 2) / samples;
  const parts: string[] = [];

  for (let i = 0; i < samples; i += 1) {
    const theta = i * stepAng;
    const warped =
      theta +
      0.18 * Math.sin(2 * theta + wA + 0.38 * p) +
      0.11 * Math.sin(4 * theta + wB - 0.52 * p);
    const lobeBroad = Math.sin(4 * warped + p1 + 0.55 * p);
    const lobeMain = Math.sin(7 * warped + p2 - 0.85 * p);
    const lobeSoft = Math.sin(11 * warped + p3 + 1.15 * p);
    const delta = 0.44 * lobeBroad + 0.38 * lobeMain + 0.18 * lobeSoft;
    const r = p <= 0.001 ? 0 : Math.max(4, baseR + plumeAmp * delta);
    const x = ox + r * Math.cos(theta);
    const y = oy + r * Math.sin(theta);
    parts.push(`${x.toFixed(1)}px ${y.toFixed(1)}px`);
  }

  return `polygon(${parts.join(",")})`;
}

function buildInkBloomKeyframes(ox: number, oy: number): string[] {
  const w = window.innerWidth;
  const h = window.innerHeight;
  const twoPi = Math.PI * 2;
  const seeds: [number, number, number, number, number, number] = [
    Math.random() * twoPi,
    Math.random() * twoPi,
    Math.random() * twoPi,
    Math.random() * twoPi,
    Math.random() * twoPi,
    Math.random() * twoPi,
  ];
  const frameCount = 30;
  const samples = 220;
  const frames: string[] = [];
  for (let i = 0; i < frameCount; i += 1) {
    const raw = i / (frameCount - 1);
    const eased = easeInk(raw);
    frames.push(buildInkBloomPolygon(w, h, ox, oy, eased, seeds, samples));
  }
  return frames;
}

function resolveOrigin(origin?: ThemeToggleOrigin): ThemeToggleOrigin {
  if (origin && Number.isFinite(origin.x) && Number.isFinite(origin.y)) {
    return origin;
  }
  const btn = document.getElementById("theme-toggle-btn");
  if (btn) {
    const rect = btn.getBoundingClientRect();
    return { x: rect.left + rect.width * 0.5, y: rect.top + rect.height * 0.5 };
  }
  return { x: window.innerWidth - 96, y: 34 };
}

export function useThemeMode(): {
  theme: ResolvedTheme;
  toggleTheme: (origin?: ThemeToggleOrigin) => void;
} {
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

  const toggleTheme = useCallback((origin?: ThemeToggleOrigin) => {
    const current = document.documentElement.dataset.theme === "dark" ? "dark" : "light";
    const target: ResolvedTheme = current === "dark" ? "light" : "dark";
    const sys = readSystemTheme();

    const commitTheme = () => {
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
      flushSync(() => {
        setTheme(target);
      });
      window.dispatchEvent(new CustomEvent<ResolvedTheme>("alphavn-theme-change", { detail: target }));
    };

    const reducedMotion =
      typeof window !== "undefined" &&
      window.matchMedia &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    const docWithVT = document as DocumentWithVT;
    if (reducedMotion || typeof docWithVT.startViewTransition !== "function") {
      commitTheme();
      return;
    }

    if (activeTransition?.skipTransition) {
      activeTransition.skipTransition();
      activeTransition = null;
    }

    const pt = resolveOrigin(origin);
    const root = document.documentElement;
    root.classList.add("theme-bloom-vt");

    const vt = docWithVT.startViewTransition(() => {
      commitTheme();
    });
    activeTransition = vt;

    vt.ready
      .then(() => {
        const frames = buildInkBloomKeyframes(pt.x, pt.y);
        root.animate(
          { clipPath: frames },
          {
            duration: 940,
            easing: "linear",
            pseudoElement: "::view-transition-new(root)",
            fill: "forwards",
          },
        );
      })
      .catch(() => {
        root.classList.remove("theme-bloom-vt");
      });

    vt.finished
      .finally(() => {
        if (activeTransition === vt) {
          activeTransition = null;
          root.classList.remove("theme-bloom-vt");
        }
      })
      .catch(() => {
        return;
      });
  }, []);

  return { theme, toggleTheme };
}
