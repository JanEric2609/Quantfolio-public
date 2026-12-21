import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { LadderState } from "../../lib/api";
import { jointSkillE, LadderCards } from "./LadderCards";

describe("jointSkillE", () => {
  it("is the mean of the candidates' skill e-values, and only exists for two or more", () => {
    expect(jointSkillE([{ e_skill: 4 }, { e_skill: 0.5 }])).toBeCloseTo(2.25);
    expect(jointSkillE([{ e_skill: 4 }])).toBeNull();
    expect(jointSkillE([])).toBeNull();
    expect(jointSkillE([{ e_skill: Number.NaN }, { e_skill: 2 }])).toBeNull();
  });
});

describe("LadderCards", () => {
  it("shows no joint line while there are no candidates", () => {
    const state = {
      candidates: [], funding: null, satellite_weight_pct: 0,
      epoch_guarantee: { earned_ever_max: 0.1, proven_ever_max: 0.01, earned_epoch1: 0.1, proven_epoch1: 0.01 },
      note: "", estimate: true, not_tax_advice: true, not_financial_advice: true,
    } as LadderState;
    render(<LadderCards state={state} />);
    expect(screen.queryByTestId("ladder-joint-e")).toBeNull();
  });
});
