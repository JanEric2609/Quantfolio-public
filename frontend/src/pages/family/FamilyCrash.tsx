import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { formatCurrency, formatPercent } from "../../lib/format";
import { useMe, useT } from "../../lib/i18n";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/card";
import { SCENARIOS } from "./riskRows";

interface Stress { scenarios?: { id: string; label: string; shock: number; loss_eur: number }[] }

/** The overview's short answer to "how bad would a crash be?": the two worst past falls, in euros. */
export function FamilyCrash() {
  const { t } = useT();
  const { data: me } = useMe();
  const stress = useQuery({ queryKey: ["family-stress"], queryFn: () => api<Stress>("/api/portfolio/stress"), staleTime: 3600_000 });
  const worst = [...(stress.data?.scenarios ?? [])].sort((a, b) => a.shock - b.shock).slice(0, 2);
  if (worst.length === 0) return null;
  return (
    <Card>
      <CardHeader>
        <CardTitle as="h2">{t("crTitle")}</CardTitle>
        <p className="text-sm text-text-secondary">{t("crHelp")}</p>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-2">
          {worst.map((s) => (
            <div key={s.id} className="rounded-lg border border-border p-3">
              <p className="text-sm text-text-secondary">{SCENARIOS[s.id] ? t(SCENARIOS[s.id]) : s.label}</p>
              <p className="text-2xl font-semibold tabular-nums text-danger">{formatCurrency(-Math.abs(s.loss_eur), { digits: 0 })}</p>
              <p className="text-sm tabular-nums text-text-secondary">{t("riskMarket")} {formatPercent(s.shock, { digits: 0 })}</p>
            </div>
          ))}
        </div>
        {me?.preferences.sections.includes("risk") && (
          <Link to="/family/risk" className="inline-flex min-h-11 items-center underline">{t("crMore")}</Link>
        )}
      </CardContent>
    </Card>
  );
}
