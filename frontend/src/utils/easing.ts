function sampleBezier(a: number, b: number, u: number): number {
  const inv = 1 - u;
  return 3 * inv * inv * u * a + 3 * inv * u * u * b + u * u * u;
}

function sampleBezierDeriv(a: number, b: number, u: number): number {
  const inv = 1 - u;
  return 3 * inv * inv * a + 6 * inv * u * (b - a) + 3 * u * u * (1 - b);
}

export function cubicBezier(x1: number, y1: number, x2: number, y2: number, x: number): number {
  if (x <= 0) {
    return 0;
  }
  if (x >= 1) {
    return 1;
  }
  let u = x;
  for (let i = 0; i < 6; i += 1) {
    const err = sampleBezier(x1, x2, u) - x;
    if (Math.abs(err) < 1e-5) {
      break;
    }
    const deriv = sampleBezierDeriv(x1, x2, u);
    if (Math.abs(deriv) < 1e-6) {
      break;
    }
    u = Math.max(0, Math.min(1, u - err / deriv));
  }
  return sampleBezier(y1, y2, u);
}

export function easeInk(t: number): number {
  return cubicBezier(0.36, 0.07, 0.22, 1.0, t);
}

export function easeLiquidLead(t: number): number {
  return cubicBezier(0.25, 0.9, 0.32, 1.0, t);
}

export function easeLiquidTrail(t: number): number {
  return cubicBezier(0.36, 0.06, 0.28, 1.0, t);
}
