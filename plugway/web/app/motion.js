// Springs as sampled linear() easings, and one place that knows about reduced motion.

const reduce = matchMedia("(prefers-reduced-motion: reduce)");
export const calm = () => reduce.matches;

function spring(duration, bounce) {
  const zeta = 1 - bounce;
  const omega = (2 * Math.PI) / (duration / 1000);
  const at = (t) => {
    if (zeta >= 1) return 1 - Math.exp(-omega * t) * (1 + omega * t);
    const damped = omega * Math.sqrt(1 - zeta * zeta);
    return 1 - Math.exp(-zeta * omega * t)
      * (Math.cos(damped * t) + ((zeta * omega) / damped) * Math.sin(damped * t));
  };
  const total = duration * 1.4;
  const steps = 48;
  const points = Array.from({ length: steps + 1 }, (_, i) => at((total / 1000) * (i / steps)));
  points[steps] = 1;
  return { duration: total, easing: `linear(${points.map((p) => p.toFixed(4)).join(",")})` };
}

export const OPEN = spring(480, 0.2);
export const CLOSE = spring(340, 0);
export const SETTLE = "cubic-bezier(.16, 1, .3, 1)";
