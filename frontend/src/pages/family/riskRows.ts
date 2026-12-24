export interface Row { name: string; weight: number }

/** The largest `keep` entries; everything smaller is added to "Other". */
export function shortRows(rows: Row[], keep: number): Row[] {
  const rest = (r: Row) => r.name === "Other" || r.name === "Not classified";
  const named = rows.filter((r) => !rest(r)).sort((a, b) => b.weight - a.weight);
  if (named.length <= keep) return rows;
  const other = named.slice(keep).reduce((s, r) => s + r.weight, rows.find((r) => r.name === "Other")?.weight ?? 0);
  return [...named.slice(0, keep), { name: "Other", weight: other }, ...rows.filter((r) => r.name === "Not classified")];
}
