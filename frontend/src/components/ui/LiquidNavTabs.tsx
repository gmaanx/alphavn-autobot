import { useCallback, useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent } from "react";
import type { WorkspaceId } from "../../types/terminal";
import { easeLiquidLead, easeLiquidTrail } from "../../utils/easing";

export interface LiquidNavTabItem {
  id: WorkspaceId;
  label: string;
  badge?: number;
}

interface LiquidNavTabsProps {
  tabs: LiquidNavTabItem[];
  activeId: WorkspaceId;
  onSelect: (id: WorkspaceId) => void;
}

interface RectBox {
  left: number;
  top: number;
  width: number;
  height: number;
}

const SLIDE_DURATION_MS = 380;

function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * t;
}

export function LiquidNavTabs({ tabs, activeId, onSelect }: LiquidNavTabsProps) {
  const navRef = useRef<HTMLElement | null>(null);
  const btnRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const rafRef = useRef<number>(0);
  const thumbRef = useRef<RectBox | null>(null);
  const prevActiveRef = useRef<WorkspaceId>(activeId);
  const activeIdRef = useRef<WorkspaceId>(activeId);
  const tabsRef = useRef<LiquidNavTabItem[]>(tabs);
  const lastSizeRef = useRef<{ w: number; h: number }>({ w: 0, h: 0 });

  activeIdRef.current = activeId;
  tabsRef.current = tabs;

  const [tabRects, setTabRects] = useState<RectBox[]>([]);
  const [navSize, setNavSize] = useState<{ w: number; h: number }>({ w: 0, h: 0 });
  const [thumb, setThumb] = useState<RectBox | null>(null);

  const cancelAnim = useCallback(() => {
    if (rafRef.current) {
      window.cancelAnimationFrame(rafRef.current);
      rafRef.current = 0;
    }
  }, []);

  const measureAll = useCallback((): { rects: RectBox[]; w: number; h: number } => {
    const nav = navRef.current;
    if (!nav) {
      return { rects: [], w: 0, h: 0 };
    }
    const list = tabsRef.current;
    const rects = list.map((_, idx) => {
      const btn = btnRefs.current[idx];
      if (!btn) {
        return { left: 0, top: 0, width: 0, height: 0 };
      }
      return {
        left: btn.offsetLeft,
        top: btn.offsetTop,
        width: btn.offsetWidth,
        height: btn.offsetHeight,
      };
    });
    return { rects, w: nav.clientWidth, h: nav.clientHeight };
  }, []);

  const syncLayout = useCallback(
    (animate: boolean) => {
      const measured = measureAll();
      lastSizeRef.current = { w: measured.w, h: measured.h };
      setTabRects(measured.rects);
      setNavSize({ w: measured.w, h: measured.h });

      const curId = activeIdRef.current;
      const activeIdx = tabsRef.current.findIndex((t) => t.id === curId);
      const target = activeIdx >= 0 ? measured.rects[activeIdx] : undefined;
      if (!target || target.width <= 0) {
        return;
      }

      const reduced =
        typeof window !== "undefined" &&
        window.matchMedia &&
        window.matchMedia("(prefers-reduced-motion: reduce)").matches;

      const current = thumbRef.current;
      cancelAnim();

      if (!animate || reduced || !current || current.width <= 0) {
        thumbRef.current = target;
        setThumb(target);
        return;
      }

      const from: RectBox = { ...current };
      const to: RectBox = { ...target };
      const fromRight = from.left + from.width;
      const toRight = to.left + to.width;
      const movingRight = to.left >= from.left;
      const startTime = performance.now();

      const tick = (now: number) => {
        const raw = Math.min(1, Math.max(0, (now - startTime) / SLIDE_DURATION_MS));
        const lead = easeLiquidLead(raw);
        const trail = easeLiquidTrail(raw);
        const leftT = movingRight ? trail : lead;
        const rightT = movingRight ? lead : trail;

        const left = lerp(from.left, to.left, leftT);
        const right = lerp(fromRight, toRight, rightT);
        const top = lerp(from.top, to.top, lead);
        const height = lerp(from.height, to.height, lead);

        const nextRect: RectBox = {
          left,
          top,
          width: Math.max(24, right - left),
          height,
        };
        thumbRef.current = nextRect;
        setThumb(nextRect);

        if (raw < 1) {
          rafRef.current = window.requestAnimationFrame(tick);
        } else {
          thumbRef.current = to;
          setThumb(to);
          rafRef.current = 0;
        }
      };

      rafRef.current = window.requestAnimationFrame(tick);
    },
    [cancelAnim, measureAll],
  );

  useLayoutEffect(() => {
    const changed = prevActiveRef.current !== activeId;
    prevActiveRef.current = activeId;
    syncLayout(changed);
  }, [activeId, tabs, syncLayout]);

  useEffect(() => {
    const nav = navRef.current;
    if (!nav) {
      return;
    }
    const ro = new ResizeObserver(() => {
      if (
        Math.abs(nav.clientWidth - lastSizeRef.current.w) > 0.5 ||
        Math.abs(nav.clientHeight - lastSizeRef.current.h) > 0.5
      ) {
        syncLayout(false);
      }
    });
    ro.observe(nav);
    if (document.fonts?.ready) {
      void document.fonts.ready.then(() => {
        if (!rafRef.current) {
          syncLayout(false);
        }
      });
    }
    return () => {
      ro.disconnect();
      cancelAnim();
    };
  }, [cancelAnim, syncLayout]);

  const handleKeyDown = (ev: KeyboardEvent<HTMLButtonElement>, idx: number) => {
    let nextIdx = -1;
    if (ev.key === "ArrowRight") {
      nextIdx = (idx + 1) % tabs.length;
    } else if (ev.key === "ArrowLeft") {
      nextIdx = (idx - 1 + tabs.length) % tabs.length;
    } else if (ev.key === "Home") {
      nextIdx = 0;
    } else if (ev.key === "End") {
      nextIdx = tabs.length - 1;
    }
    if (nextIdx >= 0) {
      ev.preventDefault();
      const targetTab = tabs[nextIdx];
      if (targetTab) {
        onSelect(targetTab.id);
        btnRefs.current[nextIdx]?.focus();
      }
    }
  };

  const hasThumb = Boolean(thumb && thumb.width > 0 && navSize.w > 0 && navSize.h > 0);
  const clipInset =
    hasThumb && thumb
      ? `inset(${thumb.top.toFixed(1)}px ${Math.max(0, navSize.w - (thumb.left + thumb.width)).toFixed(1)}px ${Math.max(0, navSize.h - (thumb.top + thumb.height)).toFixed(1)}px ${thumb.left.toFixed(1)}px round 9999px)`
      : undefined;

  return (
    <nav
      ref={navRef}
      role="tablist"
      aria-label="Workspace navigation"
      data-liquid-ready={hasThumb ? "true" : "false"}
      className="lumin-nav-links"
    >
      {hasThumb && thumb ? (
        <span
          aria-hidden="true"
          className="lumin-nav-thumb"
          style={{
            transform: `translate3d(${thumb.left.toFixed(1)}px, ${thumb.top.toFixed(1)}px, 0)`,
            width: `${thumb.width.toFixed(1)}px`,
            height: `${thumb.height.toFixed(1)}px`,
          }}
        />
      ) : null}

      {tabs.map((tab, idx) => {
        const isSelected = activeId === tab.id;
        return (
          <button
            key={tab.id}
            ref={(el) => {
              btnRefs.current[idx] = el;
            }}
            id={`tab-${tab.id}`}
            type="button"
            role="tab"
            tabIndex={isSelected ? 0 : -1}
            aria-selected={isSelected}
            onClick={() => onSelect(tab.id)}
            onKeyDown={(ev) => handleKeyDown(ev, idx)}
            className="lumin-nav-tab inline-flex items-center gap-1.5"
          >
            <span>{tab.label}</span>
            {tab.badge && tab.badge > 0 ? (
              <span className="rounded-full bg-[var(--lumin-lime)] px-1.5 py-0.5 font-mono text-[10px] font-bold text-[var(--lumin-lime-ink)]">
                {tab.badge}
              </span>
            ) : null}
          </button>
        );
      })}

      {hasThumb && clipInset ? (
        <div
          aria-hidden="true"
          className="lumin-nav-overlay"
          style={{ clipPath: clipInset }}
        >
          {tabs.map((tab, idx) => {
            const rect = tabRects[idx];
            if (!rect || rect.width <= 0) {
              return null;
            }
            return (
              <span
                key={tab.id}
                className="lumin-nav-overlay-tab"
                style={{
                  transform: `translate3d(${rect.left.toFixed(1)}px, ${rect.top.toFixed(1)}px, 0)`,
                  width: `${rect.width.toFixed(1)}px`,
                  height: `${rect.height.toFixed(1)}px`,
                }}
              >
                <span>{tab.label}</span>
                {tab.badge && tab.badge > 0 ? (
                  <span className="lumin-nav-overlay-badge">{tab.badge}</span>
                ) : null}
              </span>
            );
          })}
        </div>
      ) : null}
    </nav>
  );
}
