import { describe, expect, it } from "vitest";
import { mergeHeadlines } from "./mergeHeadlines";

describe("mergeHeadlines", () => {
  it("keeps order and drops a headline that appears in both lists", () => {
    const out = mergeHeadlines([{ title: "A" }, { title: "B" }], [{ title: "B" }, { title: "C" }]);
    expect(out.map((n) => n.title)).toEqual(["A", "B", "C"]);
  });
});
