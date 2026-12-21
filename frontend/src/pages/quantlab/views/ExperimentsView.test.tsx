import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ExperimentsView } from "./ExperimentsView";
import { ExperimentDetailSheet } from "../components/ExperimentDetailSheet";

const api = vi.fn();
vi.mock("../../../lib/api", () => ({ api: (...a: unknown[]) => api(...a) }));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

const client = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });

beforeEach(() => {
  api.mockReset();
  api.mockImplementation(async () => []);
});

describe("Experiments", () => {
  it("creates an experiment from the form", async () => {
    render(<QueryClientProvider client={client()}><ExperimentsView /></QueryClientProvider>);
    await userEvent.click(await screen.findByRole("button", { name: "New experiment" }));
    const create = screen.getByRole("button", { name: "Create" });
    expect(create).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Experiment name"), "Slow momentum");
    await userEvent.selectOptions(screen.getByLabelText("Experiment strategy"), "buy_hold");
    await userEvent.click(create);
    const post = api.mock.calls.find(([p, i]) => p === "/api/quant/experiments" && i?.method === "POST");
    expect(post).toBeTruthy();
    expect(JSON.parse(post![1].body)).toMatchObject({ name: "Slow momentum", universe: ["EUNL.DE", "VWCE.DE"], strategy_type: "buy_hold", benchmark_symbol: "EUNL.DE" });
  });

  it("sends an experiment to the graveyard with the reason", async () => {
    render(
      <QueryClientProvider client={client()}>
        <ExperimentDetailSheet experiment={{ id: "e1", name: "Old idea", strategy_type: "momentum" }} onClose={() => {}} onRun={() => {}} />
      </QueryClientProvider>,
    );
    const send = await screen.findByRole("button", { name: "Send to graveyard" });
    expect(send).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Reason for the graveyard"), "no edge after costs");
    await userEvent.click(send);
    const post = api.mock.calls.find(([p, i]) => p === "/api/quant/graveyard" && i?.method === "POST");
    expect(JSON.parse(post![1].body)).toMatchObject({ name: "Old idea", reason: "no edge after costs" });
  });
});
