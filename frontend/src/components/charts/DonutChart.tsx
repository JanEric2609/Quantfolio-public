import type { EChartsOption } from "echarts";
import { EChart, type EChartProps } from "./EChart";
import { formatNumber } from "../../lib/format";
import { useIsPhone } from "../../hooks/useMediaQuery";

export interface DonutSlice { name: string; value: number; }

export interface DonutChartProps extends Omit<EChartProps, "option"> {
  slices: DonutSlice[];
  innerRadius?: number;
  /** Largest slices shown on their own; the rest become one "Other (n)" slice. */
  maxSlices?: number;
  /** Draw the chart's own legend beside the ring (default). Off: the ring is centred and the caller lists the values. */
  showLegend?: boolean;
}

/** The largest ``maxSlices`` slices, the rest summed into "Other (n)". */
export function groupSlices(slices: DonutSlice[], maxSlices: number): DonutSlice[] {
  const sorted = slices.filter((s) => Number.isFinite(s.value) && s.value > 0).sort((a, b) => b.value - a.value);
  if (sorted.length <= maxSlices) return sorted;
  const head = sorted.slice(0, maxSlices - 1);
  const tail = sorted.slice(maxSlices - 1);
  return [...head, { name: `Other (${tail.length})`, value: tail.reduce((sum, s) => sum + s.value, 0) }];
}

export function DonutChart({ slices, innerRadius = 50, maxSlices = 8, showLegend = true, ...rest }: DonutChartProps) {
  // A phone is too narrow for ring and legend side by side: the legend goes underneath.
  const stacked = useIsPhone() && showLegend;
  const data = groupSlices(slices, maxSlices);
  // Stacked: a fixed ring band plus one 22 px legend row per slice, so no entry hides behind a pager.
  const legendTop = 196;
  const total = data.reduce((sum, s) => sum + s.value, 0) || 1;
  const pct = (v: number) => `${formatNumber((v / total) * 100, { digits: v / total < 0.01 ? 1 : 0 })} %`;
  const byName = new Map(data.map((s) => [s.name, s.value]));
  const option: EChartsOption = {
    tooltip: { trigger: "item" as const, formatter: (p: unknown) => {
      const { name, value } = p as { name: string; value: number };
      return `${name}: ${pct(value)}`;
    } },
    legend: showLegend ? {
      type: stacked ? ("plain" as const) : ("scroll" as const),
      orient: "vertical" as const,
      ...(stacked ? { left: "center", top: legendTop, itemGap: 8 } : { right: 0, top: "middle", width: "45%" }),
      formatter: (name: string) => `${name}  ${pct(byName.get(name) ?? 0)}`,
    } : { show: false },
    series: [{
      type: "pie" as const,
      center: stacked ? ["50%", 96] : [showLegend ? "28%" : "50%", "50%"],
      radius: stacked ? [Math.round((84 * innerRadius) / 75), 84] : [`${innerRadius}%`, "75%"],
      avoidLabelOverlap: true,
      itemStyle: { borderRadius: 4 },
      label: { show: false },
      emphasis: { label: { show: false } },
      data: data.map((s) => ({ name: s.name, value: s.value })),
    }],
  };
  if (!stacked) return <EChart option={option} {...rest} />;
  // The caller's fixed-height class would cut the legend off again.
  return <EChart option={option} {...rest} className={undefined} height={`${legendTop + data.length * 22 + 4}px`} />;
}
