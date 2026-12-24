import { useTx, fill } from "../../lib/pageText";
import { useEffect, useMemo } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { MaintenancePanel } from "./components/MaintenancePanel";
import { AuditPanel } from "./components/AuditPanel";
import { UpdaterPanel } from "./components/UpdaterPanel";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { formatDistanceToNow } from "date-fns";
import { AlertTriangle, ChevronRight, Loader2 } from "lucide-react";
import { toast } from "sonner";
import {
  api,
  getAppErrors,
  getJobSchedule,
  getSelfCheck,
  type LLMHealthResponse,
  type ProviderHealth,
  type ScheduledJob,
} from "../../lib/api";
import { Button } from "../../components/ui/button";
import { Skeleton } from "../../components/ui/skeleton";
import { cn } from "../../lib/utils";
import { DataCoveragePanel } from "./components/DataCoveragePanel";
import { DkbDiagnosticsPanel } from "./components/DkbDiagnosticsPanel";
import { DkbSyncLogsTable } from "./components/DkbSyncLogsTable";
import { BrokerSyncLogsTable } from "./components/BrokerSyncLogsTable";
import { ResearchExtractsPanel } from "./components/ResearchExtractsPanel";
import { useAttention, useSettingsModel } from "./lib/schema";
import { TabNav } from "../../components/composed/TabNav";
import { Table } from "../../components/ui/table";

// Provider probes older than this are history, not current state.
const OLD_RESULT_DAYS = 7;

function ago(value: string | null | undefined) {
  return value ? formatDistanceToNow(new Date(value), { addSuffix: true }) : "—";
}

function Section({ id, title, description, children }: { id: string; title: string; description?: string; children: React.ReactNode }) {
  return (
    <section id={id} aria-labelledby={`${id}-title`} className="scroll-mt-20 space-y-3">
      <div>
        <h3 id={`${id}-title`} className="text-base font-semibold text-text-primary">
          {title}
        </h3>
        {description ? <p className="text-sm text-text-secondary">{description}</p> : null}
      </div>
      {children}
    </section>
  );
}

const STATUS_TABS = [
  { param: "health", label: "Health" },
  { param: "data", label: "Data" },
  { param: "sync", label: "Bank sync" },
  { param: "updates", label: "Updates" },
] as const;

/** Which tab holds each section, so links such as /settings/status#dkb keep working. */
const SECTION_TAB: Record<string, string> = {
  providers: "data", ai: "data", extracts: "data", coverage: "data", storage: "data", maintenance: "data",
  dkb: "sync",
  updates: "updates", audit: "updates",
};

export function StatusPage() {
  const tx = useTx();
  const [params] = useSearchParams();
  const { hash } = useLocation();
  const section = hash.slice(1);
  const wanted = params.get("tab") ?? SECTION_TAB[section] ?? "health";
  const tab = STATUS_TABS.some((t) => t.param === wanted) ? wanted : "health";

  useEffect(() => {
    if (!section) return;
    // The section may still be loading on the first frame; one short delay is enough.
    const timer = window.setTimeout(() => document.getElementById(section)?.scrollIntoView({ block: "start" }), 100);
    return () => window.clearTimeout(timer);
  }, [section, tab]);

  return (
    <div className="space-y-8">
      <header className="space-y-3">
        <h2 className="font-display text-2xl font-semibold text-text-primary">{tx("Status & jobs")}</h2>
        <TabNav ariaLabel={tx("Status sections")} defaultParam={tab} tabs={STATUS_TABS.map((t) => ({ param: t.param, label: tx(t.label) }))} />
      </header>
      {tab === "health" ? (
        <>
          <SelfCheckSection />
          <JobsSection />
          <ErrorsSection />
          <AlertsSection />
        </>
      ) : null}
      {tab === "data" ? (
        <>
          <ProvidersSection />
          <AiSection />
          <Section id="extracts" title={tx("Research extracts")} description={tx("Point-in-time data behind Discover's insider, analyst-revision and factor signals. The WRDS exports are refreshed by hand; a stale one leaves its signal empty.")}>
            <ResearchExtractsPanel />
          </Section>
          <Section id="coverage" title={tx("Price coverage")} description={tx("How much bar history is stored per symbol. Pick a symbol to see its range, gaps and source.")}>
            <DataCoveragePanel />
          </Section>
          <Section id="maintenance" title={tx("Data jobs")} description={tx("Run a data refresh by hand when a price or macro series looks stale.")}>
            <MaintenancePanel />
          </Section>
          <StorageSection />
        </>
      ) : null}
      {tab === "sync" ? (
        <Section id="dkb" title={tx("Bank & broker sync")} description={tx("FinTS self-test and the history of DKB syncs, then the Scalable and Trading 212 syncs.")}>
          <DkbDiagnosticsPanel />
          <div className="rounded-lg border border-border bg-surface p-4">
            <h4 className="mb-3 text-sm font-medium">{tx("DKB sync history")}</h4>
            <DkbSyncLogsTable />
          </div>
          <div className="rounded-lg border border-border bg-surface p-4">
            <h4 className="mb-3 text-sm font-medium">{tx("Scalable and Trading 212 sync history")}</h4>
            <BrokerSyncLogsTable />
          </div>
        </Section>
      ) : null}
      {tab === "updates" ? (
        <>
          <Section id="updates" title={tx("Updates")} description={tx("Check or run the deploy from here (admin only).")}>
            <UpdaterPanel />
          </Section>
          <Section id="audit" title={tx("Audit log")} description={tx("The latest recorded events: syncs, setting changes, trades.")}>
            <AuditPanel />
          </Section>
        </>
      ) : null}
    </div>
  );
}

function SelfCheckSection() {
  const tx = useTx();
  const check = useQuery({ queryKey: ["errors", "self-check"], queryFn: getSelfCheck });
  const result = check.data;
  return (
    <Section
      id="self-check"
      title={tx("Daily self-check")}
      description={tx("Every morning at 06:00 UTC the server checks backups, prices, jobs, broker syncs, disk space and errors, and sends any problem to Telegram. On Mondays it also confirms when everything is fine.")}
    >
      {check.isLoading ? <Skeleton className="h-16 w-full" /> : null}
      {check.isError ? <p className="text-sm text-danger">{tx("Could not load the last self-check.")}</p> : null}
      {result && !result.ran_at ? (
        <p className="text-sm text-text-secondary">
          {tx("It has not run yet.")} <code className="font-mono text-xs">quantfolio-update</code> {tx("installs it; it then runs the next morning.")}
        </p>
      ) : null}
      {result?.ran_at ? (
        <div className="space-y-2 rounded-lg border border-border bg-surface p-4 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <span className={cn("h-2 w-2 rounded-full", result.problems.length ? "bg-danger" : "bg-success")} aria-hidden="true" />
            <span className="font-medium">
              {result.problems.length ? fill(tx(result.problems.length === 1 ? "{n} problem" : "{n} problems"), { n: result.problems.length }) : tx("All fine")}
            </span>
            <span className="text-text-muted">
              {tx("· ran")}{" "}{ago(result.ran_at)} · {result.notified ? tx("sent to Telegram") : tx("no message sent")}
            </span>
          </div>
          {result.problems.length ? (
            <ul className="space-y-1.5">
              {result.problems.map((problem) => (
                <li key={problem.id} className="flex items-start gap-2">
                  <AlertTriangle
                    className={cn("mt-0.5 h-4 w-4 shrink-0", problem.severity === "error" ? "text-danger" : "text-warn")}
                    aria-hidden="true"
                  />
                  <span>
                    <span className="font-medium">{problem.title}</span>
                    <span className="text-text-secondary"> — {problem.detail}</span>
                  </span>
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}
    </Section>
  );
}

function ErrorsSection() {
  const tx = useTx();
  const errors = useQuery({ queryKey: ["errors", "recent"], queryFn: () => getAppErrors(7), refetchInterval: 60_000 });
  return (
    <Section
      id="errors"
      title={tx("Errors")}
      description={tx("Unexpected server errors and page crashes from the last 7 days. The same error is one row with a count.")}
    >
      {errors.isLoading ? <Skeleton className="h-16 w-full" /> : null}
      {errors.isError ? <p className="text-sm text-danger">{tx("Could not load the error log.")}</p> : null}
      {errors.data && errors.data.length === 0 ? <p className="text-sm text-text-secondary">{tx("No errors in the last 7 days.")}</p> : null}
      {errors.data && errors.data.length ? (
        <div className="overflow-x-auto rounded-lg border border-border bg-surface">
          <Table className="w-full text-sm">
            <thead className="border-b border-border text-left text-xs text-text-muted">
              <tr>
                <th className="px-4 py-2 font-medium">{tx("Error")}</th>
                <th className="px-4 py-2 font-medium">{tx("Where")}</th>
                <th className="px-4 py-2 font-medium">{tx("Last seen")}</th>
                <th className="px-4 py-2 font-medium">{tx("Count")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {errors.data.map((row) => (
                <tr key={row.id}>
                  <td className="px-4 py-2 align-top">
                    <div className="font-medium">
                      {row.kind} <span className="text-xs font-normal text-text-muted">({row.source === "client" ? "browser" : "server"})</span>
                    </div>
                    <div className="max-w-md truncate text-xs text-text-secondary" title={row.message}>
                      {row.message || "—"}
                    </div>
                  </td>
                  <td className="px-4 py-2 align-top font-mono text-xs text-text-secondary">{row.location || "—"}</td>
                  <td className="whitespace-nowrap px-4 py-2 align-top text-text-secondary">{ago(row.last_seen)}</td>
                  <td className="px-4 py-2 align-top">{row.count}</td>
                </tr>
              ))}
            </tbody>
          </Table>
        </div>
      ) : null}
    </Section>
  );
}

export interface AlertBudget {
  week_start: string;
  total: number;
  budget: number;
  over_budget: boolean;
  by_source: Record<string, number>;
}

interface DbSizes { engine: string; total_bytes: number; tables: { name: string; rows: number; bytes: number | null }[]; note: string }

const mb = (bytes: number) => `${(bytes / 1_048_576).toFixed(bytes >= 10_485_760 ? 0 : 1)} MB`;

function StorageSection() {
  const tx = useTx();
  const q = useQuery<DbSizes>({ queryKey: ["db-sizes"], queryFn: () => api<DbSizes>("/api/status/db-sizes"), staleTime: 3600_000 });
  const d = q.data;
  return (
    <Section id="storage" title={tx("Database size")} description={tx("The largest tables, so growth is measured before anything is optimised.")}>
      {q.isError ? <p className="text-sm text-danger">{tx("Could not load the database size.")}</p> : null}
      {d ? (
        <div className="space-y-2 rounded-lg border border-border bg-surface p-4 text-sm" data-testid="db-sizes">
          <p>{tx("Total")} <span className="font-mono tabular-nums">{mb(d.total_bytes)}</span> ({d.engine})</p>
          <ul className="divide-y divide-border">
            {d.tables.map((t) => (
              <li key={t.name} className="flex justify-between gap-3 py-1.5 text-xs">
                <span className="min-w-0 truncate">{t.name}</span>
                <span className="shrink-0 font-mono tabular-nums text-text-secondary">
                  {t.rows.toLocaleString("en-GB")} rows{t.bytes != null ? `, ${mb(t.bytes)}` : ""}
                </span>
              </li>
            ))}
          </ul>
        </div>
      ) : q.isError ? null : (
        <Skeleton className="h-24 w-full rounded-md" />
      )}
    </Section>
  );
}

function AlertsSection() {
  const tx = useTx();
  const q = useQuery<AlertBudget>({ queryKey: ["alert-budget"], queryFn: () => api<AlertBudget>("/api/notifications/alert-budget") });
  const d = q.data;
  return (
    <Section id="alerts" title={tx("Alerts this week")} description={tx("Telegram alerts sent since Monday. Frequent pushes make people trade more, so the count stays visible.")}>
      {q.isError ? <p className="text-sm text-danger">{tx("Could not load the alert count.")}</p> : null}
      {d ? (
        <div className="space-y-2 rounded-lg border border-border bg-surface p-4 text-sm" data-testid="alert-budget">
          <p>
            <span className={cn("font-mono tabular-nums", d.over_budget && "text-warn")}>{d.total}</span> {fill(tx("of {n} allowed"), { n: d.budget })}
            {Object.keys(d.by_source).length > 0 ? (
              <span className="text-text-muted"> ({Object.entries(d.by_source).map(([k, v]) => `${k} ${v}`).join(", ")})</span>
            ) : null}
          </p>
          <p className="text-xs text-text-muted">
            <Link to="/settings/notes-alerts" className="text-accent hover:underline">{tx("Change the weekly budget")}</Link>
          </p>
        </div>
      ) : (
        <Skeleton className="h-16 w-full rounded-md" />
      )}
    </Section>
  );
}

function humanJob(id: string) {
  const text = id.replace(/_/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function ResultBadge({ status }: { status: string | null }) {
  const styles: Record<string, string> = {
    success: "bg-success/15 text-success",
    error: "bg-danger/15 text-danger",
    warning: "bg-warn/15 text-warn",
    running: "bg-info/15 text-info",
  };
  const label = status ?? "never ran";
  return <span className={cn("rounded px-1.5 py-0.5 text-xs font-medium", styles[status ?? ""] ?? "bg-surface-3 text-text-muted")}>{label}</span>;
}

function JobsTable({ jobs, retired }: { jobs: ScheduledJob[]; retired?: boolean }) {
  const tx = useTx();
  return (
    <div className="overflow-x-auto rounded-lg border border-border bg-surface">
      <Table className="w-full text-sm">
        <thead className="border-b border-border text-left text-xs text-text-muted">
          <tr>
            <th className="px-4 py-2 font-medium">{tx("Job")}</th>
            {!retired ? <th className="px-4 py-2 font-medium">{tx("Schedule")}</th> : null}
            <th className="px-4 py-2 font-medium">{tx("Last run")}</th>
            {!retired ? <th className="px-4 py-2 font-medium">{tx("Next run")}</th> : null}
            <th className="px-4 py-2 font-medium">{tx("Result")}</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {jobs.map((job) => (
            <tr key={job.id} className={cn(retired && "text-text-muted")}>
              <td className="px-4 py-2 align-top">
                <div className="font-medium">{humanJob(job.id)}</div>
                {job.last_error ? (
                  <div className="max-w-md truncate text-xs text-danger" title={job.last_error}>
                    {job.last_error}
                  </div>
                ) : null}
              </td>
              {!retired ? <td className="whitespace-nowrap px-4 py-2 align-top text-text-secondary">{job.schedule ?? "—"}</td> : null}
              <td className="whitespace-nowrap px-4 py-2 align-top text-text-secondary">{ago(job.last_run)}</td>
              {!retired ? <td className="whitespace-nowrap px-4 py-2 align-top text-text-secondary">{ago(job.next_run)}</td> : null}
              <td className="whitespace-nowrap px-4 py-2 align-top">
                <ResultBadge status={job.last_status} />
                {job.total_runs ? (
                  <span className="ml-2 text-xs text-text-muted">
                    {job.success_rate}% of {job.total_runs}
                  </span>
                ) : null}
              </td>
            </tr>
          ))}
        </tbody>
      </Table>
    </div>
  );
}

function JobsSection() {
  const tx = useTx();
  const schedule = useQuery({ queryKey: ["jobs", "schedule"], queryFn: getJobSchedule, refetchInterval: 60_000 });
  const attention = useAttention();
  const model = useSettingsModel();
  const pending = attention.data?.pending_restart ?? [];
  const labels = new Map(model?.entries.map((entry) => [entry.key, entry.label]) ?? []);
  const jobs = useMemo(
    () => [...(schedule.data?.jobs ?? [])].sort((a, b) => (a.last_status === "error" ? -1 : 0) - (b.last_status === "error" ? -1 : 0) || a.id.localeCompare(b.id)),
    [schedule.data],
  );
  const worker = schedule.data?.worker;

  return (
    <Section id="jobs" title={tx("Worker & jobs")} description={tx("The background worker runs every scheduled job; DKB sync stays manual.")}>
      {schedule.isLoading ? <Skeleton className="h-40 w-full" /> : null}
      {schedule.isError ? <p className="text-sm text-danger">{tx("Could not load the job schedule.")}</p> : null}
      {schedule.data ? (
        <>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span
              className={cn("h-2 w-2 rounded-full", worker ? (worker.alive ? "bg-success" : "bg-danger") : "bg-text-muted/50")}
              aria-hidden="true"
            />
            {worker ? (
              <span>
                <span className="font-medium">{worker.alive ? tx("Worker running") : tx("Worker not responding")}</span>
                <span className="text-text-muted">{" "}{fill(tx("· started {started_at} · last heartbeat {beat_at}"), { started_at: ago(worker.started_at), beat_at: ago(worker.beat_at) })}</span>
              </span>
            ) : (
              <span className="text-text-secondary">
                {tx("The worker hasn't published its schedule yet — it does after its next restart. Until then every job name ever recorded is listed.")}
              </span>
            )}
          </div>
          {pending.length ? (
            <div role="status" className="flex items-start gap-2 rounded-md border border-warn/40 bg-warn/10 p-3 text-sm">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warn" aria-hidden="true" />
              <span>
                {tx("Saved but not active until")} <code className="font-mono text-xs">quantfolio-worker</code> {tx("restarts:")}{" "}
                {pending.map((key) => labels.get(key) ?? key).join(", ")}.
              </span>
            </div>
          ) : null}
          <JobsTable jobs={jobs} />
          {schedule.data.retired.length ? (
            <details className="group">
              <summary className="flex cursor-pointer list-none items-center gap-1.5 text-sm text-text-secondary hover:text-text-primary">
                <ChevronRight className="h-4 w-4 transition-transform group-open:rotate-90" aria-hidden="true" />
                {fill(tx(schedule.data.retired.length === 1 ? "{n} retired job" : "{n} retired jobs"), { n: schedule.data.retired.length })}{" "}{tx("(history only, no longer scheduled)")}
              </summary>
              <div className="mt-3">
                <JobsTable jobs={schedule.data.retired} retired />
              </div>
            </details>
          ) : null}
        </>
      ) : null}
    </Section>
  );
}

function ProvidersSection() {
  const tx = useTx();
  const queryClient = useQueryClient();
  const health = useQuery<{ providers: ProviderHealth[] }>({
    queryKey: ["provider-health"],
    queryFn: () => api<{ providers: ProviderHealth[] }>("/api/market/providers/health"),
  });
  const test = useMutation({
    mutationFn: (provider: string) => api<ProviderHealth>(`/api/market/providers/${provider}/test`, { method: "POST" }),
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ["provider-health"] });
      (data.available ? toast.success : toast.warning)(`${data.provider}: ${data.message}`);
    },
    onError: (error: Error) => toast.error(fill(tx("Test failed: {message}"), { message: error.message })),
  });

  const providers = useMemo(() => {
    const byProvider = new Map<string, ProviderHealth[]>();
    for (const row of health.data?.providers ?? []) {
      byProvider.set(row.provider, [...(byProvider.get(row.provider) ?? []), row]);
    }
    return [...byProvider.entries()].sort(([a], [b]) => a.localeCompare(b));
  }, [health.data]);

  return (
    <Section
      id="providers"
      title={tx("Data providers")}
      description={fill(tx("Latest probe per provider and capability. Results older than {OLD_RESULT_DAYS} days are shown faded — they describe a probe nobody re-ran."), { OLD_RESULT_DAYS })}
    >
      {health.isLoading ? <Skeleton className="h-32 w-full" /> : null}
      {health.isError ? <p className="text-sm text-danger">{tx("Could not load provider health.")}</p> : null}
      {providers.length ? (
        <ul className="divide-y divide-border rounded-lg border border-border bg-surface">
          {providers.map(([provider, rows]) => {
            const main = rows.find((row) => row.capability === "status") ?? rows[0];
            return (
              <li key={provider} className="flex flex-wrap items-start gap-3 px-4 py-3">
                <span className={cn("mt-1.5 h-2 w-2 shrink-0 rounded-full", main.available ? "bg-success" : main.configured ? "bg-danger" : "bg-text-muted/50")} aria-hidden="true" />
                <div className="min-w-0 flex-1 space-y-0.5">
                  <p className="text-sm font-medium">{provider}</p>
                  {rows.map((row) => {
                    const updated = row.updated_at ?? row.last_success_at ?? null;
                    const old = updated ? Date.now() - new Date(updated).getTime() > OLD_RESULT_DAYS * 86_400_000 : false;
                    return (
                      <p key={row.capability} className={cn("text-xs", old ? "text-text-muted/60" : "text-text-secondary")}>
                        <span className="font-medium">{row.capability}</span>: {row.available ? "ok" : "unavailable"}
                        {row.message ? ` — ${row.message}` : ""}
                        {updated ? <span className="text-text-muted"> · {ago(updated)}</span> : null}
                      </p>
                    );
                  })}
                </div>
                <Button type="button" variant="outline" size="sm" disabled={test.isPending} onClick={() => test.mutate(provider)}>
                  {test.isPending && test.variables === provider ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" aria-hidden="true" /> : null}
                  {tx("Test")}
                </Button>
              </li>
            );
          })}
        </ul>
      ) : null}
      <p className="text-xs text-text-muted">
        {tx("Keys and priority are set under")}{" "}
        <Link to="/settings/market-data" className="text-accent hover:underline">
          {tx("Connections › Market data")}
        </Link>
        .
      </p>
    </Section>
  );
}

function AiSection() {
  const tx = useTx();
  const health = useQuery<LLMHealthResponse>({
    queryKey: ["llm-health"],
    queryFn: () => api<LLMHealthResponse>("/api/finagent/llm/health"),
  });
  const queue = useQuery<{ pending_interactive: number; pending_batch_research: number; pending_routine: number; in_flight: number; completed: number }>({
    queryKey: ["llm-queue"],
    queryFn: () => api("/api/finagent/llm/queue"),
  });
  const routing = useQuery<{ interactive: string; batch_research: string; routine: string }>({
    queryKey: ["llm-routing"],
    queryFn: () => api("/api/finagent/llm/routing"),
  });
  const rows: [string, boolean | undefined][] = [
    ["Local LLM", health.data?.local_llama_up],
    ["Anthropic (optional)", health.data?.anthropic_reachable],
    ["OpenAI (optional)", health.data?.openai_reachable],
  ];
  return (
    <Section id="ai" title={tx("AI models")}>
      {health.isError ? <p className="text-sm text-danger">{tx("Could not load LLM health.")}</p> : null}
      <ul className="divide-y divide-border rounded-lg border border-border bg-surface">
        {rows.map(([label, ok]) => (
          <li key={label} className="flex items-center gap-3 px-4 py-2.5 text-sm">
            <span className={cn("h-2 w-2 rounded-full", ok ? "bg-success" : "bg-text-muted/50")} aria-hidden="true" />
            <span className="flex-1">{label}</span>
            <span className="text-xs text-text-muted">{health.isLoading ? tx("checking…") : ok ? "reachable" : tx("not reachable / not configured")}</span>
          </li>
        ))}
      </ul>
      {health.data?.last_check ? <p className="text-xs text-text-muted">{fill(tx("Checked {last_check}"), { last_check: ago(health.data.last_check) })}</p> : null}
      {queue.data && routing.data ? (
        <p className="text-xs text-text-muted" data-testid="llm-queue">{fill(tx("Queue: {n} waiting, {in_flight} running. Routing: chat {interactive}, research {batch_research}, routine {routine}."), { n: queue.data.pending_interactive + queue.data.pending_batch_research + queue.data.pending_routine, in_flight: queue.data.in_flight, interactive: routing.data.interactive, batch_research: routing.data.batch_research, routine: routing.data.routine })}</p>
      ) : null}
    </Section>
  );
}
