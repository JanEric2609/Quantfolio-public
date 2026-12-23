import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "../../../lib/api";
import { Button } from "../../../components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "../../../components/ui/card";
import { useTx } from "../../../lib/pageText";
import { clearApiCache } from "../../../lib/pwa";

type SignIn = { id: string; device: string; created_at: string; last_seen_at: string; current: boolean };

/** Where this account is signed in, and one button that ends every sign-in. Used by owner and family pages. */
export function SessionList() {
  const tx = useTx();
  const sessions = useQuery({ queryKey: ["sessions"], queryFn: () => api<SignIn[]>("/api/auth/sessions"), retry: false });
  const endAll = useMutation({
    mutationFn: () => api("/api/auth/sessions/end-all", { method: "POST" }),
    onSuccess: async () => {
      await clearApiCache();
      window.location.assign("/login");
    },
  });
  const rows = Array.isArray(sessions.data) ? sessions.data : [];
  return (
    <Card data-testid="session-list">
      <CardHeader><CardTitle as="h2">{tx("Signed-in devices")}</CardTitle></CardHeader>
      <CardContent className="space-y-3">
        <ul className="divide-y divide-border">
          {rows.map((s) => (
            <li key={s.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
              <span>{s.device}{s.current ? <span className="text-text-muted"> ({tx("this device")})</span> : null}</span>
              <span className="text-text-muted">{tx("last used")} {new Date(s.last_seen_at).toLocaleString("de-DE", { dateStyle: "short", timeStyle: "short" })}</span>
            </li>
          ))}
        </ul>
        <Button variant="outline" onClick={() => endAll.mutate()} disabled={endAll.isPending}>{tx("Sign out everywhere")}</Button>
        {endAll.isError ? <p role="alert" className="text-sm text-danger">{tx("That did not work. Try again.")}</p> : null}
      </CardContent>
    </Card>
  );
}
