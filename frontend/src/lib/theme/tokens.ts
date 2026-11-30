/**
 * Colour tokens for code that cannot use a Tailwind class or a CSS variable
 * (ECharts draws on a canvas). The values come from styles.css, so a chart and
 * the page around it never disagree; the fallback only applies when there is no DOM.
 */
export type ColorToken = "success" | "danger" | "warn" | "info" | "accent" | "text-muted" | "text-secondary" | "border";

const FALLBACK: Record<ColorToken, [number, number, number]> = {
  success: [38, 201, 125],
  danger: [255, 92, 98],
  warn: [234, 179, 8],
  info: [59, 130, 246],
  accent: [56, 168, 255],
  "text-muted": [150, 155, 168],
  "text-secondary": [179, 179, 179],
  border: [41, 46, 58],
};

export function token(name: ColorToken, alpha = 1): string {
  let rgb = FALLBACK[name];
  if (typeof document !== "undefined") {
    const raw = getComputedStyle(document.documentElement).getPropertyValue(`--c-${name}`).trim();
    const parts = raw.split(/\s+/).map(Number);
    if (parts.length === 3 && parts.every((n) => Number.isFinite(n))) rgb = parts as [number, number, number];
  }
  return alpha >= 1 ? `rgb(${rgb.join(",")})` : `rgba(${rgb.join(",")},${alpha})`;
}
