import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { StatusPage } from "./StatusPage";

vi.mock("./components/UpdaterPanel", () => ({ UpdaterPanel: () => <p>updater panel</p> }));
vi.mock("./components/AuditPanel", () => ({ AuditPanel: () => null }));
vi.mock("./components/DkbDiagnosticsPanel", () => ({ DkbDiagnosticsPanel: () => <p>dkb diagnostics</p> }));
vi.mock("./components/DkbSyncLogsTable", () => ({ DkbSyncLogsTable: () => null }));
vi.mock("./components/BrokerSyncLogsTable", () => ({ BrokerSyncLogsTable: () => null }));
vi.mock("../../lib/api", () => ({
  api: () => new Promise(() => {}),
  getAppErrors: () => new Promise(() => {}),
  getJobSchedule: () => new Promise(() => {}),
  getSelfCheck: () => new Promise(() => {}),
  getSettings: () => new Promise(() => {}),
  getSettingsAttention: () => new Promise(() => {}),
  getSettingsSchema: () => new Promise(() => {}),
}));

function open(path: string) {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <StatusPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("status tabs", () => {
  it("opens on health", () => {
    open("/settings/status");
    expect(screen.getByText("Daily self-check")).toBeTruthy();
    expect(screen.queryByText("dkb diagnostics")).toBeNull();
  });
  it("an old section link opens its tab", () => {
    open("/settings/status#dkb");
    expect(screen.getByText("dkb diagnostics")).toBeTruthy();
  });
  it("the updates tab can be linked directly", () => {
    open("/settings/status?tab=updates");
    expect(screen.getByText("updater panel")).toBeTruthy();
  });
});
