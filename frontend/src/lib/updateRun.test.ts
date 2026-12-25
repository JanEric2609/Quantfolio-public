import { describe, expect, it } from "vitest";
import { follow, LOST_AFTER_MS, type UpdaterState } from "./updateRun";

const state = (over: Partial<UpdaterState>): UpdaterState => ({ configured: true, state: "idle", busy: false, status: null, ...over });

describe("follow", () => {
  it("tracks a run from queued through its steps to done", () => {
    const queued = follow(state({ busy: true, state: "queued", pending: { id: "a", mode: "update" } }), null, 1000);
    expect(queued.tracked).toMatchObject({ key: "a", step: "queued", startedAt: 1000 });
    const running = state({
      busy: true,
      state: "running",
      status: { id: "a", state: "running", mode: "update" },
      progress: { state: "running", step: "web_build", started_at: "s" },
    });
    const step = follow(running, queued.tracked, 5000);
    expect(step.tracked).toMatchObject({ key: "a", step: "web_build", startedAt: 1000 });
    expect(follow(state({ status: { id: "a", state: "ok" } }), step.tracked, 9000).outcome).toBe("ok");
    expect(follow(state({ status: { id: "a", state: "failed" } }), step.tracked, 9000).outcome).toBe("failed");
  });

  it("ignores a preflight-only check and an old finished run", () => {
    expect(follow(state({ busy: true, state: "queued", pending: { id: "c", mode: "check" } }), null, 0).tracked).toBeNull();
    expect(follow(state({ state: "ok", status: { id: "old", state: "ok" } }), null, 0).tracked).toBeNull();
  });

  it("waits out the gap between the host taking the request and reporting, then gives up", () => {
    const tracked = { key: "a", withLlm: false, startedAt: 0, seenAt: 0, step: null };
    const gap = state({ status: { id: "old", state: "ok" } });
    expect(follow(gap, tracked, 10_000).outcome).toBe("running");
    expect(follow(gap, tracked, LOST_AFTER_MS + 1).outcome).toBe("failed");
  });

  it("follows a run started on the host console", () => {
    const running = follow(state({ busy: true, state: "running", progress: { state: "running", step: "deps", started_at: "t" } }), null, 0);
    expect(running.tracked).toMatchObject({ key: "t", step: "deps" });
    const done = state({ progress: { state: "ok", step: "verify", started_at: "t" } });
    expect(follow(done, running.tracked, 1000).outcome).toBe("ok");
  });
});
