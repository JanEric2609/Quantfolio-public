import { PageHeader } from "../../components/composed/PageHeader";
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { useMe, useT, type TextKey } from "../../lib/i18n";
import { formatPercent } from "../../lib/format";
import { Card, CardContent } from "../../components/ui/card";
import { currentMix, useWealth, type Bucket } from "./familyData";

const BUCKETS: { id: Bucket; label: TextKey }[] = [
  { id: "equities", label: "goalShares" },
  { id: "bonds", label: "goalBonds" },
  { id: "cash", label: "goalCash" },
];

interface Target { asset_type: string; target_pct: number; tolerance_pct: number }

/** Family "My mix" section: pick a target split and see how far the real book is from it. */
export function FamilyGoal() {
  const { t } = useT();
  const { data: me } = useMe();
  const qc = useQueryClient();
  const wealth = useWealth();
  const saved = useQuery({ queryKey: ["family-target"], queryFn: () => api<{ allocations: Target[] }>("/api/portfolio/target-allocation") });
  const [edit, setEdit] = useState<Record<Bucket, number>>({ equities: 0, bonds: 0, cash: 0 });
  const [done, setDone] = useState(false);

  useEffect(() => {
    if (!saved.data) return;
    const next = { equities: 0, bonds: 0, cash: 0 };
    for (const a of saved.data.allocations) if (a.asset_type in next) next[a.asset_type as Bucket] = a.target_pct;
    setEdit(next);
  }, [saved.data]);

  const save = useMutation({
    mutationFn: () =>
      api("/api/portfolio/target-allocation", {
        method: "PUT",
        body: JSON.stringify(BUCKETS.map((b) => ({ asset_type: b.id, target_pct: edit[b.id], tolerance_pct: 5 }))),
      }),
    onSuccess: () => { setDone(true); void qc.invalidateQueries({ queryKey: ["family-target"] }); },
  });

  const level = me?.preferences.knowledge_level ?? "beginner";
  const now = currentMix(wealth.data?.positions ?? [], wealth.data?.cash_value ?? 0);
  const total = BUCKETS.reduce((s, b) => s + (edit[b.id] || 0), 0);
  const valid = Math.abs(total - 100) < 0.01;
  const hasTarget = (saved.data?.allocations.length ?? 0) > 0;
  const gaps = BUCKETS.map((b) => ({ ...b, gap: (edit[b.id] || 0) - now[b.id] })).sort((a, b) => a.gap - b.gap);
  const worst = gaps[gaps.length - 1];
  const low = gaps[0];
  const far = hasTarget && valid && worst.gap > 5;

  return (
    <>
      <PageHeader title={t("secGoal")} />
      <p className="text-text-secondary">{level === "expert" ? t("goalIntroExpert") : t("goalIntroBeginner")}</p>
      {saved.isError || wealth.isError ? <p role="alert">{t("failed")}</p> : null}
      <Card>
        <CardContent className="space-y-4 pt-6">
          {BUCKETS.map((b) => (
            <label key={b.id} className="block space-y-1">
              <span className="flex items-baseline justify-between gap-2 text-base">
                <span className="font-medium">{t(b.label)}</span>
                <span className="text-text-secondary">{t("goalNow")} {formatPercent(now[b.id] / 100, { digits: 0 })}</span>
              </span>
              <span className="flex items-center gap-2">
                <input
                  type="number"
                  inputMode="decimal"
                  min={0}
                  max={100}
                  step={1}
                  aria-label={`${t(b.label)} ${t("goalTarget")} %`}
                  className="h-11 w-24 rounded-md border border-border bg-surface px-3 text-base"
                  value={edit[b.id]}
                  onChange={(e) => { setDone(false); setEdit({ ...edit, [b.id]: Math.max(0, Math.min(100, Number(e.target.value) || 0)) }); }}
                />
                <span aria-hidden="true">%</span>
              </span>
            </label>
          ))}
          {/* Nothing typed yet is not a mistake: say what to do, without the red warning. */}
          {total === 0 ? <p className="text-text-secondary">{t("goalStart")}</p> : (
            <p className={valid ? "text-text-secondary" : "text-danger"} role={valid ? undefined : "alert"}>
              {t("goalTotal")}: {total} % {valid ? "" : `· ${t("goalMustBe100")}`}
            </p>
          )}
          <button
            type="button"
            disabled={!valid || save.isPending}
            onClick={() => save.mutate()}
            className="inline-flex min-h-11 items-center rounded-md bg-accent px-5 text-base font-medium text-white disabled:opacity-50"
          >
            {t("goalSave")}
          </button>
          {done ? <p role="status">{t("goalSaved")}</p> : null}
          {save.isError ? <p role="alert">{t("failed")}</p> : null}
        </CardContent>
      </Card>
      {hasTarget && valid ? (
        <p className="text-base">
          {far
            ? `${t("goalMove")} ${formatPercent(worst.gap / 100, { digits: 0 })} ${t("goalFrom")} ${t(low.label)} ${t("goalTo")} ${t(worst.label)}.`
            : t("goalOnTrack")}
        </p>
      ) : null}
      {level === "beginner" ? <p className="text-sm text-text-secondary">{t("goalNoteBeginner")}</p> : null}
    </>
  );
}
