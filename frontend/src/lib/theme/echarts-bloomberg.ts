import { echarts } from "../echarts";

const PALETTE = ["#38a8ff", "#26c97d", "#a78bfa", "#ff5c62", "#22d3ee", "#facc15", "#f472b6", "#fb923c"];

echarts.registerTheme("bloomberg", {
  color: PALETTE,
  backgroundColor: "transparent",
  textStyle: { fontFamily: "Inter, sans-serif", color: "#b3b3b3" },
  title: { textStyle: { color: "#fafafa", fontWeight: 600 } },
  grid: { top: 32, left: 48, right: 24, bottom: 40, borderColor: "#292e3a", containLabel: true },
  legend: { textStyle: { color: "#b3b3b3" } },
  xAxis: {
    axisLine:  { lineStyle: { color: "#292e3a" } },
    axisLabel: { color: "#b3b3b3", fontFamily: "JetBrains Mono, ui-monospace, monospace" },
    splitLine: { lineStyle: { color: "#222631" } },
  },
  yAxis: {
    axisLine:  { lineStyle: { color: "#292e3a" } },
    axisLabel: { color: "#b3b3b3", fontFamily: "JetBrains Mono, ui-monospace, monospace" },
    splitLine: { lineStyle: { color: "#222631" } },
  },
  tooltip: {
    backgroundColor: "#222631",
    borderColor: "#3b4252",
    borderWidth: 1,
    textStyle: { color: "#fafafa", fontFamily: "JetBrains Mono, ui-monospace, monospace", fontSize: 12 },
  },
});

echarts.registerTheme("bloomberg-light", {
  color: PALETTE,
  backgroundColor: "transparent",
  textStyle: { fontFamily: "Inter, sans-serif", color: "#666666" },
  title: { textStyle: { color: "#222631", fontWeight: 600 } },
  grid: { top: 32, left: 48, right: 24, bottom: 40, borderColor: "#e0e0e0", containLabel: true },
  legend: { textStyle: { color: "#666666" } },
  xAxis: {
    axisLine:  { lineStyle: { color: "#e0e0e0" } },
    axisLabel: { color: "#666666", fontFamily: "JetBrains Mono, ui-monospace, monospace" },
    splitLine: { lineStyle: { color: "#f0f0f0" } },
  },
  yAxis: {
    axisLine:  { lineStyle: { color: "#e0e0e0" } },
    axisLabel: { color: "#666666", fontFamily: "JetBrains Mono, ui-monospace, monospace" },
    splitLine: { lineStyle: { color: "#f0f0f0" } },
  },
  tooltip: {
    backgroundColor: "#ffffff",
    borderColor: "#e0e0e0",
    borderWidth: 1,
    textStyle: { color: "#222631", fontFamily: "JetBrains Mono, ui-monospace, monospace", fontSize: 12 },
  },
});
