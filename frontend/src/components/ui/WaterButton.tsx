import {
  useEffect,
  useId,
  useRef,
  useState,
  type ButtonHTMLAttributes,
  type MouseEvent,
  type ReactNode,
} from "react";

export type WaterTone = "black" | "lime" | "ghost" | "danger";

interface WaterButtonProps extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, "children"> {
  tone?: WaterTone;
  children: ReactNode;
}

const HARMONICS: ReadonlyArray<readonly [number, number, number, number]> = [
  [165.0, 1.45, 0.45, 0.8],
  [104.0, -2.15, 0.32, 1.3],
  [68.0, 3.05, 0.16, 1.9],
  [44.0, -4.1, 0.08, 2.6],
];

function buildWaveGeometry(
  w: number,
  h: number,
  p: number,
  elapsed: number,
  phases: readonly [number, number, number, number],
  slosh: number,
): { fillD: string; crestD: string } {
  if (p <= 0.002 || w <= 2 || h <= 2) {
    return { fillD: "", crestD: "" };
  }
  if (p >= 0.996 && Math.abs(slosh) < 0.2) {
    return {
      fillD: `M -2 -2 L ${w + 2} -2 L ${w + 2} ${h + 2} L -2 ${h + 2} Z`,
      crestD: "",
    };
  }

  const yBase = h + 2.5 - p * (h + 5.0);
  const rimCalm = 1.0 - Math.pow(p, 4.5);
  const riseBell = Math.max(0.28, Math.sin(Math.PI * Math.pow(p, 0.72)));
  const chopAmp = Math.min(h * 0.22, 6.0) * riseBell * rimCalm;

  const steps = Math.max(10, Math.min(34, Math.ceil((w + 8) / 7)));
  const x0 = -4;
  const dx = (w + 8) / steps;
  const pts: Array<[number, number]> = [];
  const twoPi = Math.PI * 2;

  for (let i = 0; i <= steps; i += 1) {
    const x = x0 + i * dx;
    const u = (x - w * 0.5) / Math.max(1, w);
    let eta = 0;
    for (let k = 0; k < HARMONICS.length; k += 1) {
      const harmonic = HARMONICS[k];
      const ph = phases[k];
      if (!harmonic || ph === undefined) {
        continue;
      }
      const [wl, omega, weight, modW] = harmonic;
      const breath = 0.72 + 0.28 * Math.sin(modW * elapsed + ph * 1.7);
      eta += weight * breath * Math.sin((twoPi * x) / wl + omega * elapsed + ph);
    }
    const wallCurl = -0.22 * Math.abs(slosh) * (4 * u * u - 0.33);
    const y = Math.min(h + 4, yBase + chopAmp * eta + (slosh * u + wallCurl) * Math.max(0.32, rimCalm));
    pts.push([x, y]);
  }

  const first = pts[0];
  const last = pts[pts.length - 1];
  if (!first || !last) {
    return { fillD: "", crestD: "" };
  }
  let crest = `M ${first[0].toFixed(1)} ${first[1].toFixed(1)}`;
  for (let i = 0; i < pts.length - 1; i += 1) {
    const cur = pts[i];
    const nxt = pts[i + 1];
    if (!cur || !nxt) {
      continue;
    }
    const mx = (cur[0] + nxt[0]) * 0.5;
    const my = (cur[1] + nxt[1]) * 0.5;
    crest += ` Q ${cur[0].toFixed(1)} ${cur[1].toFixed(1)} ${mx.toFixed(1)} ${my.toFixed(1)}`;
  }
  crest += ` L ${last[0].toFixed(1)} ${last[1].toFixed(1)}`;
  const fillD = `${crest} L ${last[0].toFixed(1)} ${(h + 6).toFixed(1)} L ${first[0].toFixed(1)} ${(h + 6).toFixed(1)} Z`;
  return { fillD, crestD: p > 0.02 && p < 0.97 ? crest : "" };
}

export function WaterButton({
  tone = "black",
  type = "button",
  className = "",
  children,
  disabled,
  onMouseEnter,
  onMouseLeave,
  onMouseDown,
  ...rest
}: WaterButtonProps) {
  const clipId = useId();
  const btnRef = useRef<HTMLButtonElement | null>(null);
  const rafRef = useRef<number>(0);
  const progressRef = useRef(0);
  const targetRef = useRef(0);
  const sloshRef = useRef(0);
  const lastTimeRef = useRef(0);
  const originRef = useRef(performance.now());
  const phasesRef = useRef<[number, number, number, number]>([
    Math.random() * Math.PI * 2,
    Math.random() * Math.PI * 2,
    Math.random() * Math.PI * 2,
    Math.random() * Math.PI * 2,
  ]);
  const [wave, setWave] = useState<{ fillD: string; crestD: string; p: number; w: number; h: number }>({
    fillD: "",
    crestD: "",
    p: 0,
    w: 0,
    h: 0,
  });

  const startLoop = () => {
    if (rafRef.current) {
      return;
    }
    lastTimeRef.current = performance.now();
    const tick = (now: number) => {
      const dt = Math.min(0.05, Math.max(0.001, (now - lastTimeRef.current) / 1000));
      lastTimeRef.current = now;

      const reduced =
        typeof window !== "undefined" &&
        window.matchMedia &&
        window.matchMedia("(prefers-reduced-motion: reduce)").matches;

      const target = targetRef.current;
      const diff = target - progressRef.current;
      if (reduced) {
        progressRef.current = target;
        sloshRef.current = 0;
      } else {
        const speed = target > progressRef.current ? 7.4 : 6.2;
        progressRef.current += diff * (1 - Math.exp(-speed * dt));
        if (Math.abs(target - progressRef.current) < 0.002) {
          progressRef.current = target;
        }
        sloshRef.current *= Math.exp(-4.2 * dt);
      }

      const el = btnRef.current;
      const w = el ? el.clientWidth : 0;
      const h = el ? el.clientHeight : 0;
      const elapsed = (now - originRef.current) / 1000;
      const geom = buildWaveGeometry(
        w,
        h,
        progressRef.current,
        elapsed,
        phasesRef.current,
        sloshRef.current,
      );

      setWave({ fillD: geom.fillD, crestD: geom.crestD, p: progressRef.current, w, h });

      const active =
        Math.abs(targetRef.current - progressRef.current) > 0.002 ||
        Math.abs(sloshRef.current) > 0.15 ||
        (progressRef.current > 0.01 && progressRef.current < 0.99);

      if (active) {
        rafRef.current = window.requestAnimationFrame(tick);
      } else {
        rafRef.current = 0;
      }
    };
    rafRef.current = window.requestAnimationFrame(tick);
  };

  useEffect(() => {
    return () => {
      if (rafRef.current) {
        window.cancelAnimationFrame(rafRef.current);
      }
    };
  }, []);

  const handleEnter = (ev: MouseEvent<HTMLButtonElement>) => {
    if (!disabled) {
      const rect = ev.currentTarget.getBoundingClientRect();
      const relX = (ev.clientX - rect.left) / Math.max(1, rect.width) - 0.5;
      sloshRef.current = Math.max(-6, Math.min(6, -relX * 11));
      targetRef.current = 1;
      startLoop();
    }
    onMouseEnter?.(ev);
  };

  const handleLeave = (ev: MouseEvent<HTMLButtonElement>) => {
    targetRef.current = 0;
    sloshRef.current *= 0.5;
    startLoop();
    onMouseLeave?.(ev);
  };

  const handleDown = (ev: MouseEvent<HTMLButtonElement>) => {
    if (!disabled) {
      sloshRef.current = (Math.random() > 0.5 ? 1 : -1) * 4.5;
      startLoop();
    }
    onMouseDown?.(ev);
  };

  const safeClip = `wb-${clipId.replace(/[^a-zA-Z0-9_-]/g, "")}`;
  const showWater = wave.p > 0.002 && wave.w > 0 && wave.h > 0;

  return (
    <button
      ref={btnRef}
      type={type}
      disabled={disabled}
      onMouseEnter={handleEnter}
      onMouseLeave={handleLeave}
      onMouseDown={handleDown}
      data-water-tone={tone}
      className={`knap-water-btn ${className}`}
      {...rest}
    >
      <span className="knap-water-base">{children}</span>

      {showWater ? (
        <>
          <svg
            aria-hidden="true"
            width={wave.w}
            height={wave.h}
            viewBox={`0 0 ${wave.w} ${wave.h}`}
            className="pointer-events-none absolute inset-0 h-full w-full overflow-hidden rounded-[inherit]"
          >
            <defs>
              <clipPath id={safeClip}>
                <path d={wave.fillD} />
              </clipPath>
            </defs>
          </svg>

          <span
            aria-hidden="true"
            className="knap-water-fill"
            style={{ clipPath: `url(#${safeClip})` }}
          >
            {children}
          </span>

          {wave.crestD ? (
            <svg
              aria-hidden="true"
              width={wave.w}
              height={wave.h}
              viewBox={`0 0 ${wave.w} ${wave.h}`}
              className="pointer-events-none absolute inset-0 z-20 h-full w-full overflow-hidden rounded-[inherit]"
            >
              <path d={wave.crestD} fill="none" className="knap-water-crest" strokeWidth="1.25" />
            </svg>
          ) : null}
        </>
      ) : null}
    </button>
  );
}
