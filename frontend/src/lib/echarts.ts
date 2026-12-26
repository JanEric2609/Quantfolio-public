import * as echarts from "echarts/core";
import langDE from "echarts/i18n/langDE-obj.js";
import {
  BarChart,
  CandlestickChart,
  HeatmapChart,
  LineChart,
  PieChart,
  SankeyChart,
  ScatterChart,
} from "echarts/charts";
import {
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  TooltipComponent,
  VisualMapComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";

echarts.use([
  BarChart,
  CandlestickChart,
  DataZoomComponent,
  GridComponent,
  HeatmapChart,
  LegendComponent,
  LineChart,
  PieChart,
  SankeyChart,
  ScatterChart,
  TooltipComponent,
  VisualMapComponent,
  CanvasRenderer,
]);

echarts.registerLocale("DE", langDE);

export { echarts };

/**
 * zrender nulls `painter` on dispose, but `refreshImmediately` / `_refresh` (reached from a
 * late frame or resize after a chart unmounted, e.g. switching Quant Lab tabs) do not check
 * `_disposed`, so they threw "Cannot read properties of null (reading 'refresh')". Make both
 * no-ops on a disposed instance. Idempotent.
 */
export function guardDisposedZrender(): void {
  const host = document.createElement("div");
  const zr = echarts.zrender.init(host, { renderer: "svg" } as never);
  const proto = Object.getPrototypeOf(zr) as Record<string, unknown> & { __disposedGuard?: boolean };
  if (!proto.__disposedGuard) {
    for (const name of ["refreshImmediately", "_refresh"]) {
      const original = proto[name] as (this: { _disposed?: boolean }, ...a: unknown[]) => unknown;
      proto[name] = function (this: { _disposed?: boolean }, ...args: unknown[]) {
        if (this._disposed) return undefined;
        return original.apply(this, args);
      };
    }
    proto.__disposedGuard = true;
  }
  zr.dispose();
}

if (typeof document !== "undefined") guardDisposedZrender();
