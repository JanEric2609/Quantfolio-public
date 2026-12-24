import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../lib/api";
import { formatDate } from "../../lib/format";
import { useT, type TextKey } from "../../lib/i18n";
import { Button } from "../../components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/card";
import { Input } from "../../components/ui/input";

type Link = { connected: boolean; last_synced: string | null };
type Sync = { session_id: string; state: string; depot_unread?: boolean };

const END: Record<string, TextKey> = {
  confirmed: "dkbDone",
  cached: "dkbCached",
  failed: "dkbFailed",
  expired: "dkbExpired",
  needs_manual_tan: "dkbManual",
};

/** Status requests that may fail in a row before the update counts as failed. */
const MAX_MISSES = 5;

/** The member's own DKB link: save the login, update with a push approval, remove. */
export function DkbConnect() {
  const { t } = useT();
  const queryClient = useQueryClient();
  const { data } = useQuery({ queryKey: ["family-dkb"], queryFn: () => api<Link>("/api/me/dkb") });
  const [username, setUsername] = useState("");
  const [pin, setPin] = useState("");
  const [note, setNote] = useState<TextKey | null>(null);
  const [busy, setBusy] = useState(false);
  const [asked, setAsked] = useState(false);
  const timer = useRef<number | undefined>(undefined);
  // An update keeps being followed after this card closes (the wizard's "Done", or another page),
  // so that the figures refresh and the person still hears how it ended.
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const save = useMutation({
    mutationFn: () => api<Link>("/api/me/dkb", { method: "PUT", body: JSON.stringify({ username, pin }) }),
    onSuccess: (next) => {
      setPin("");
      setUsername("");
      setNote(null);
      queryClient.setQueryData(["family-dkb"], next);
    },
  });

  const finish = (state: string, depotUnread = false) => {
    // "Done" would be wrong with the depot missing: say so, and that a new try is possible today.
    const end = depotUnread && state === "confirmed" ? "dkbNoDepot" : END[state] ?? "dkbFailed";
    setBusy(false);
    setNote(end);
    void queryClient.invalidateQueries({ queryKey: ["family-dkb"] });
    if (state === "confirmed") void queryClient.invalidateQueries();
    if (!mounted.current) {
      const message = t(end);
      if (end === "dkbDone" || end === "dkbCached") toast.success(message);
      else toast.error(message);
    }
  };
  const poll = (id: string, misses = 0) => {
    timer.current = window.setTimeout(async () => {
      // Signed out in the meantime: nothing left to follow.
      if (!window.location.pathname.startsWith("/family") && !mounted.current) return;
      try {
        const s = await api<Sync>(`/api/me/dkb/sync/status?session_id=${encodeURIComponent(id)}`);
        if (END[s.state]) finish(s.state, s.depot_unread);
        else poll(id);
      } catch {
        // A phone can drop a request while its owner approves in the DKB app: the update itself goes on.
        if (misses >= MAX_MISSES) finish("failed");
        else poll(id, misses + 1);
      }
    }, 3000);
  };
  const update = async () => {
    setBusy(true);
    setNote("dkbWaiting");
    try {
      const s = await api<Sync>("/api/me/dkb/sync", { method: "POST" });
      if (END[s.state]) finish(s.state);
      else poll(s.session_id);
    } catch {
      finish("failed");
    }
  };
  const remove = async () => {
    setAsked(false);
    window.clearTimeout(timer.current);
    try {
      await api("/api/me/dkb", { method: "DELETE" });
    } catch {
      setNote("failed");
      return;
    } finally {
      setBusy(false);
    }
    setNote("dkbRemoved");
    queryClient.setQueryData(["family-dkb"], { connected: false, last_synced: null });
    // Everything shown came partly from the bank: dividends and risk too.
    void queryClient.invalidateQueries();
  };

  return (
    <Card>
      <CardHeader><CardTitle as="h2">{t("dkbTitle")}</CardTitle></CardHeader>
      <CardContent className="space-y-3">
        <p className="text-sm text-text-secondary">{t("dkbIntro")}</p>
        {data?.connected ? (
          <>
            <p className="font-medium">{t("dkbConnected")}</p>
            <p className="text-sm text-text-secondary">
              {data.last_synced ? `${t("dkbLast")} ${formatDate(data.last_synced)}` : t("dkbNever")}
            </p>
            <div className="flex flex-wrap gap-3">
              <Button className="min-h-11" disabled={busy} onClick={() => void update()}>{t("dkbUpdate")}</Button>
              {!asked && <Button className="min-h-11" variant="outline" onClick={() => setAsked(true)}>{t("dkbRemove")}</Button>}
            </div>
            {asked && (
              <div role="group" aria-label={t("dkbRemove")} className="space-y-2">
                <p>{t("dkbRemoveAsk")}</p>
                <div className="flex flex-wrap gap-3">
                  <Button className="min-h-11" variant="outline" onClick={() => setAsked(false)}>{t("cancel")}</Button>
                  <Button className="min-h-11" variant="destructive" onClick={() => void remove()}>{t("removeYes")}</Button>
                </div>
              </div>
            )}
          </>
        ) : (
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              save.mutate();
            }}
          >
            <label className="block text-sm font-medium">
              {t("dkbUser")}
              <Input className="mt-1 min-h-11" autoComplete="off" autoCapitalize="none" autoCorrect="off" spellCheck={false} value={username} onChange={(e) => setUsername(e.target.value)} />
            </label>
            <label className="block text-sm font-medium">
              {t("dkbPin")}
              <Input className="mt-1 min-h-11" type="password" autoComplete="off" value={pin} onChange={(e) => setPin(e.target.value)} />
            </label>
            <Button className="min-h-11" type="submit" disabled={!username || !pin || save.isPending}>{t("dkbSave")}</Button>
            {save.isError && <p role="alert" className="text-sm text-danger">{t("failed")}</p>}
          </form>
        )}
        {note && <p role="status" className="text-sm">{t(note)}</p>}
      </CardContent>
    </Card>
  );
}
