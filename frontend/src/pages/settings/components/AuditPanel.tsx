import { useTx } from "../../../lib/pageText";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../../lib/api";
import { Badge } from "../../../components/ui/badge";
import { formatDateTime } from "../../../lib/format";

interface AuditEvent {
  id: string;
  event_type: string;
  source: string;
  severity: string;
  message: string;
  created_at: string;
}

const SEVERITIES = ["all", "critical", "error", "warning", "info"];
const tone = (s: string) => (s === "error" || s === "critical" ? "danger" : s === "warning" ? "warning" : "secondary");

/** The most recent audit events, filterable by severity. */
export function AuditPanel() {
  const tx = useTx();
  const [severity, setSeverity] = useState("all");
  const events = useQuery({
    queryKey: ["audit", severity],
    queryFn: () => api<AuditEvent[]>(`/api/audit?limit=50${severity === "all" ? "" : `&severity=${severity}`}`),
  });
  return (
    <div className="space-y-3 rounded-lg border border-border bg-surface p-4">
      <div className="flex gap-1.5" role="group" aria-label={tx("Severity")}>
        {SEVERITIES.map((s) => (
          <button
            key={s}
            type="button"
            aria-pressed={s === severity}
            onClick={() => setSeverity(s)}
            className={`rounded-full border px-3 py-0.5 text-xs ${s === severity ? "border-accent text-accent" : "border-border text-text-secondary"}`}
          >
            {s}
          </button>
        ))}
      </div>
      {events.isError ? (
        <p role="alert" className="text-sm text-danger">{tx("Couldn't load the audit log.")}</p>
      ) : events.isPending ? (
        <p className="text-sm text-text-muted">{tx("Loading…")}</p>
      ) : (events.data ?? []).length === 0 ? (
        <p className="text-sm text-text-muted">{tx("No events.")}</p>
      ) : (
        <ul className="divide-y divide-border text-sm">
          {(events.data ?? []).map((e) => (
            <li key={e.id} className="flex items-baseline justify-between gap-3 py-1.5">
              <span className="min-w-0 truncate">
                <Badge variant={tone(e.severity) as "danger" | "warning" | "secondary"} className="mr-2">{e.severity}</Badge>
                <span className="text-text-muted">{e.source} · {e.event_type}: </span>
                {e.message}
              </span>
              <span className="shrink-0 font-mono text-xs text-text-muted">{formatDateTime(e.created_at)}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
