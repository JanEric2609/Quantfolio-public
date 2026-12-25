import { useQuery } from "@tanstack/react-query";
import { Lightbulb, Newspaper } from "lucide-react";
import { PageHeader } from "../../components/composed/PageHeader";
import { Card, CardContent } from "../../components/ui/card";
import { api } from "../../lib/api";
import { formatDate } from "../../lib/format";
import { useT } from "../../lib/i18n";

interface NewsLine { title: string; url: string | null; source: string; ticker: string | null; published_at: string | null }
interface Ideas { as_of: string | null; items: { symbol: string; name: string | null }[] }

/** News on the member's own investments and on the markets in general. */
export function FamilyNews() {
  const { t } = useT();
  const q = useQuery({ queryKey: ["family-news"], queryFn: () => api<NewsLine[]>("/api/me/news") });
  return (
    <div className="space-y-6">
      <PageHeader title={t("secNews")} subtitle={t("secNewsHelp")} icon={<Newspaper className="h-6 w-6" />} />
      {q.isError ? <p role="alert" className="text-danger">{t("rdFailed")}</p> : null}
      {q.data ? (
        <Card><CardContent className="pt-6">
          {q.data.length === 0 ? <p className="text-text-secondary">{t("rdNoNews")}</p> : (
            <ul className="divide-y divide-border">
              {q.data.map((n, i) => (
                <li key={n.url ?? i} className="py-3">
                  {n.url
                    ? <a href={n.url} target="_blank" rel="noreferrer" className="flex min-h-11 items-center underline">{n.title}</a>
                    : <p>{n.title}</p>}
                  <p className="text-sm text-text-muted">
                    {[n.published_at ? formatDate(n.published_at) : null, n.source, n.ticker].filter(Boolean).join(" · ")}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </CardContent></Card>
      ) : null}
    </div>
  );
}

/** The names on the latest Discover shortlist, to read only. */
export function FamilyIdeas() {
  const { t } = useT();
  const q = useQuery({ queryKey: ["family-ideas"], queryFn: () => api<Ideas>("/api/me/ideas") });
  return (
    <div className="space-y-6">
      <PageHeader title={t("secIdeas")} subtitle={t("secIdeasHelp")} icon={<Lightbulb className="h-6 w-6" />} />
      {q.isError ? <p role="alert" className="text-danger">{t("rdFailed")}</p> : null}
      {q.data ? (
        <Card><CardContent className="space-y-3 pt-6">
          {q.data.items.length === 0 ? <p className="text-text-secondary">{t("rdNoIdeas")}</p> : (
            <>
              <p className="text-sm text-text-secondary">{t("rdAsOf")} {formatDate(q.data.as_of ?? "")}</p>
              <ul className="divide-y divide-border">
                {q.data.items.map((c) => (
                  <li key={c.symbol} className="flex justify-between gap-4 py-3">
                    <span>{c.name ?? c.symbol}</span>
                    <span className="shrink-0 font-mono text-text-muted">{c.symbol}</span>
                  </li>
                ))}
              </ul>
            </>
          )}
          <p className="text-sm text-text-muted">{t("rdIdeasNote")}</p>
        </CardContent></Card>
      ) : null}
    </div>
  );
}
