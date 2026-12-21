import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { TrustForwardLab } from "../../lib/api";
import { ForwardLabPanel } from "./ForwardLabPanel";

const apiMock = vi.fn();
vi.mock("../../lib/api", () => ({ api: (...args: unknown[]) => apiMock(...args) }));

const data: TrustForwardLab = {
  start: "2026-11-10",
  alpha: 0.01,
  threshold_single: 100,
  note: "Before trading costs; daily rebalanced; recorded forward only.",
  signals: [
    {
      signal: "momentum_12_1",
      label: "12-1 month momentum",
      source: "Jegadeesh & Titman 1993",
      days: 120,
      mean_daily: 0.0004,
      ci90_daily: [-0.0001, 0.0009],
      e_skill: 3.2,
      e_harm: 0.4,
      names: 1210,
      state: "collecting",
      robustness: { false_alarm: 0.012, without_best_days: 1.1, first_half: 2.0, second_half: 1.6 },
    },
    {
      signal: "news_tone",
      label: "Overnight AI reading of the headlines (7 nights)",
      source: "Lopez-Lira & Tang 2023",
      days: 0,
      e_skill: 1,
      e_harm: 1,
      names: 0,
      state: "not_started",
    },
  ],
};

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ForwardLabPanel />
    </QueryClientProvider>,
  );
}

describe("ForwardLabPanel", () => {
  beforeEach(() => {
    apiMock.mockReset();
    apiMock.mockResolvedValue(data);
  });

  it("shows each signal's state, evidence and stress checks", async () => {
    renderPanel();
    const row = await screen.findByTestId("forward-lab-momentum_12_1");
    expect(row).toHaveTextContent("Collecting");
    expect(row).toHaveTextContent("120 days on 1210 stocks");
    expect(row).toHaveTextContent("works 3,20");
    expect(row).toHaveTextContent("1,2 %");
    expect(screen.getByTestId("forward-lab-news_tone")).toHaveTextContent("No day scored yet.");
    expect(screen.getByText(/passes 200 for the strongest of the 2/)).toBeInTheDocument();
    expect(apiMock).toHaveBeenCalledWith("/api/trust/forward-lab");
  });

  it("shows the two shadow checks when the server sends them", async () => {
    apiMock.mockResolvedValue({
      ...data,
      checks: {
        news_follow: {
          nights: 12,
          ic_past: { mean: 0.21, t: 4, n: 12 },
          sign_agreement: 0.62,
          forward: { "1": { mean: 0.01, t: 0.5, n: 11 }, "5": { mean: 0.02, t: 0.8, n: 7 } },
          resid: { "1": { mean: 0, t: 0, n: 11 }, "5": { mean: 0.005, t: 0.2, n: 7 } },
        },
        dispersion: {
          latest: { as_of: "2026-12-04", dispersion: 0.012, percentile_in_history: 0.4 },
          history: { dispersion: { ic: 0.1, n: 500, n_eff: 23 }, realised_vol_baseline: { ic: null, n: 500, n_eff: 23 } },
          forward: { dispersion: { ic: null, n: 0, n_eff: 0 }, realised_vol_baseline: { ic: null, n: 0, n_eff: 0 } },
          corr_with_vol: 0.7,
        },
      },
    });
    renderPanel();
    const box = await screen.findByTestId("forward-lab-checks");
    expect(box).toHaveTextContent("12 nights");
    expect(box).toHaveTextContent("40th percentile");
  });

  it("says when the lab is unavailable", async () => {
    apiMock.mockRejectedValue(new Error("down"));
    renderPanel();
    expect(await screen.findByText("The forward-test lab is unavailable right now.")).toBeInTheDocument();
  });

  it("shows how many regime alarms were followed by a real fall", async () => {
    const side = (alarms: object) => ({ days_flagged: 10, flips_per_year: 2, overlay_max_drawdown: -0.1, overlay_ann_vol: 0.1, alarms });
    apiMock.mockResolvedValue({
      ...data,
      checks: {
        news_follow: { nights: 0 },
        dispersion: { latest: { dispersion: null } },
        regime_rule: {
          status: "ok", start: "2026-12-14", rule_flagged_now: false, model_flagged_now: false, common_days: 100,
          common: {
            days: 100, agreement: 0.9, buy_hold: { max_drawdown: -0.2, ann_vol: 0.15 },
            rule: side({ alarms: 4, hits: 1, false_alarms: 2, pending: 1, hit_rate: 1 / 3, false_alarms_per_year: 5 }),
            model: side({ alarms: 0, hits: 0, false_alarms: 0, pending: 0, hit_rate: null, false_alarms_per_year: null }),
          },
        },
      },
    });
    renderPanel();
    const line = await screen.findByTestId("regime-alarms");
    expect(line).toHaveTextContent("4 alarms, 33 % of 3 hit, 5,0 false alarms a year, 1 still open");
    expect(line).toHaveTextContent("no alarms yet");
  });
});
