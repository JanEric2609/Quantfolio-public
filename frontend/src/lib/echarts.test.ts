import { describe, expect, it } from "vitest";
import { echarts, guardDisposedZrender } from "./echarts";

describe("disposed zrender guard", () => {
  it("does not throw when a late refresh reaches a disposed chart", () => {
    const zr = echarts.zrender.init(document.createElement("div"), { renderer: "svg" } as never);
    zr.dispose();
    expect(() => (zr as unknown as { refreshImmediately(): void }).refreshImmediately()).not.toThrow();
    expect(() => (zr as unknown as { _refresh(o: object): void })._refresh({})).not.toThrow();
  });

  it("is idempotent", () => {
    guardDisposedZrender();
    guardDisposedZrender();
    const zr = echarts.zrender.init(document.createElement("div"), { renderer: "svg" } as never);
    zr.dispose();
    expect(() => (zr as unknown as { refreshImmediately(): void }).refreshImmediately()).not.toThrow();
  });
});
