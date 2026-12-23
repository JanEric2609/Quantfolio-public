import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Copy, KeyRound, Link2, Trash2, UserRound } from "lucide-react";
import { api, type FamilyAccount, type InviteCreated, type InviteSummary } from "../../lib/api";
import { fill, useTx } from "../../lib/pageText";
import { Button } from "../../components/ui/button";
import { Input } from "../../components/ui/input";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "../../components/ui/alert-dialog";

const CARD = "space-y-3 rounded-lg border border-border bg-surface p-4";

function LanguageSelect({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  const tx = useTx();
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)} className="h-10 w-full rounded-md border border-border bg-surface px-3 text-sm">
      <option value="de">{tx("Deutsch")}</option>
      <option value="en">{tx("English")}</option>
    </select>
  );
}

/** The owner adds, resets and removes family accounts (simple interface, own data, own language). */
export function FamilyAccountsPage() {
  const tx = useTx();
  const queryClient = useQueryClient();
  const accounts = useQuery({ queryKey: ["family-accounts"], queryFn: () => api<FamilyAccount[]>("/api/family/users") });
  const invites = useQuery({ queryKey: ["family-invites"], queryFn: () => api<InviteSummary[]>("/api/family/invites") });
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [language, setLanguage] = useState("de");
  const [inviteLabel, setInviteLabel] = useState("");
  const [inviteLanguage, setInviteLanguage] = useState("de");
  const [inviteUrl, setInviteUrl] = useState<string | null>(null);
  const [resetting, setResetting] = useState<FamilyAccount | null>(null);
  const [newPassword, setNewPassword] = useState("");
  const [removing, setRemoving] = useState<FamilyAccount | null>(null);
  const fail = (error: Error) => toast.error(error.message);

  const createInvite = useMutation({
    mutationFn: () =>
      api<InviteCreated>("/api/family/invites", { method: "POST", body: JSON.stringify({ label: inviteLabel, language: inviteLanguage }) }),
    onSuccess: async (invite) => {
      setInviteUrl(`${window.location.origin}/invite#${invite.token}`);
      setInviteLabel("");
      await queryClient.invalidateQueries({ queryKey: ["family-invites"] });
    },
    onError: fail,
  });
  const revokeInvite = useMutation({
    mutationFn: (id: string) => api(`/api/family/invites/${id}`, { method: "DELETE" }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["family-invites"] }),
    onError: fail,
  });
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["family-accounts"] });
  const create = useMutation({
    mutationFn: () => api("/api/family/users", { method: "POST", body: JSON.stringify({ username, password, language }) }),
    onSuccess: async () => {
      setUsername("");
      setPassword("");
      toast.success(tx("Account created. Give them the username and password."));
      await refresh();
    },
    onError: fail,
  });
  const reset = useMutation({
    mutationFn: ({ id, pw }: { id: string; pw: string }) =>
      api(`/api/family/users/${id}/password`, { method: "POST", body: JSON.stringify({ password: pw }) }),
    onSuccess: () => toast.success(tx("Password changed. They are signed out everywhere.")),
    onError: fail,
  });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/api/family/users/${id}`, { method: "DELETE" }),
    onSuccess: refresh,
    onError: fail,
  });
  const copy = async (url: string) => {
    try {
      await navigator.clipboard.writeText(url);
      toast.success(tx("Link copied"));
    } catch {
      toast.error(tx("Copying did not work. Select the link and copy it by hand."));
    }
  };

  const rows = accounts.data ?? [];
  const open = invites.data ?? [];

  return (
    <div className="space-y-6">
      <header className="space-y-1">
        <h2 className="font-display text-2xl font-semibold text-text-primary">{tx("Family accounts")}</h2>
        <p className="text-sm text-text-secondary">{tx("Their own simple view and holdings. They never see your data.")}</p>
      </header>

      <section className={CARD} aria-labelledby="invite-title">
        <h3 id="invite-title" className="flex items-center gap-2 font-medium">
          <Link2 className="h-4 w-4 text-accent" aria-hidden="true" />
          {tx("Invite link")}
        </h3>
        <p className="text-sm text-text-secondary">{tx("They choose their own username and password. Works once, for 7 days.")}</p>
        <form
          className="grid items-end gap-3 sm:grid-cols-[minmax(0,1fr)_10rem_auto]"
          onSubmit={(event) => {
            event.preventDefault();
            createInvite.mutate();
          }}
        >
          <label className="block space-y-1 text-sm">
            {tx("Name (for your list)")}
            <Input value={inviteLabel} onChange={(e) => setInviteLabel(e.target.value)} maxLength={80} />
          </label>
          <label className="block space-y-1 text-sm">
            {tx("Language")}
            <LanguageSelect value={inviteLanguage} onChange={setInviteLanguage} />
          </label>
          <Button type="submit" disabled={createInvite.isPending}>{tx("Create invite link")}</Button>
        </form>
        {inviteUrl ? (
          <div className="space-y-2 rounded-md border border-accent/40 bg-accent/10 p-3 text-sm">
            <p>{tx("Copy it now, it is shown only once:")}</p>
            <code className="block select-all break-all">{inviteUrl}</code>
            <Button size="sm" onClick={() => void copy(inviteUrl)}>
              <Copy className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
              {tx("Copy")}
            </Button>
          </div>
        ) : null}
        {open.length ? (
          <ul className="divide-y divide-border border-t border-border text-sm">
            {open.map((i) => (
              <li key={i.id} className="flex items-center justify-between gap-3 py-2">
                <span>
                  {i.label || tx("Invite")}
                  <span className="text-text-muted">
                    {" "}· {i.language.toUpperCase()} · {tx("until")} {new Date(i.expires_at).toLocaleDateString()}
                  </span>
                </span>
                <Button variant="outline" size="sm" onClick={() => revokeInvite.mutate(i.id)}>{tx("Revoke")}</Button>
              </li>
            ))}
          </ul>
        ) : null}
      </section>

      <section className="space-y-2" aria-labelledby="accounts-title">
        <h3 id="accounts-title" className="text-xs font-semibold uppercase tracking-wide text-text-muted">{tx("Accounts")}</h3>
        <ul className="divide-y divide-border rounded-lg border border-border bg-surface">
          {rows.length === 0 ? <li className="p-4 text-sm text-text-secondary">{tx("No family accounts yet.")}</li> : null}
          {rows.map((a) => (
            <li key={a.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
              <span className="flex items-center gap-3">
                <UserRound className="h-4 w-4 text-text-muted" aria-hidden="true" />
                <span className="font-medium">{a.username}</span>
                <span className="text-sm text-text-muted">
                  {a.language.toUpperCase()} · {a.onboarded ? tx("set up") : tx("not signed in yet")}
                </span>
              </span>
              <span className="flex gap-2">
                <Button variant="outline" size="sm" onClick={() => { setNewPassword(""); setResetting(a); }}>
                  <KeyRound className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                  {tx("Reset password")}
                </Button>
                <Button variant="ghost" size="sm" className="text-danger hover:text-danger" onClick={() => setRemoving(a)}>
                  <Trash2 className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                  {tx("Delete")}
                </Button>
              </span>
            </li>
          ))}
        </ul>
      </section>

      <details className="rounded-lg border border-border bg-surface p-4">
        <summary className="cursor-pointer text-sm font-medium">{tx("Create the account yourself instead")}</summary>
        <form
          className="mt-4 grid items-end gap-3 sm:grid-cols-2"
          onSubmit={(event) => {
            event.preventDefault();
            create.mutate();
          }}
        >
          <label className="block space-y-1 text-sm">
            {tx("Username")}
            <Input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="off" />
          </label>
          <label className="block space-y-1 text-sm">
            {tx("Password (at least 8 characters)")}
            <Input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" />
          </label>
          <label className="block space-y-1 text-sm">
            {tx("Language")}
            <LanguageSelect value={language} onChange={setLanguage} />
          </label>
          <Button type="submit" className="sm:justify-self-start" disabled={username.trim().length < 2 || password.length < 8 || create.isPending}>
            {tx("Create account")}
          </Button>
        </form>
      </details>

      <AlertDialog open={resetting !== null} onOpenChange={(next) => { if (!next) { setResetting(null); setNewPassword(""); } }}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{fill(tx("New password for {name}"), { name: resetting?.username ?? "" })}</AlertDialogTitle>
            <AlertDialogDescription>{tx("At least 8 characters. They are signed out everywhere.")}</AlertDialogDescription>
          </AlertDialogHeader>
          <Input
            type="password"
            aria-label={tx("New password")}
            autoComplete="new-password"
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
          />
          <AlertDialogFooter>
            <AlertDialogCancel>{tx("Cancel")}</AlertDialogCancel>
            <AlertDialogAction
              disabled={newPassword.length < 8}
              onClick={() => resetting && reset.mutate({ id: resetting.id, pw: newPassword })}
            >
              {tx("Set password")}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      <AlertDialog open={removing !== null} onOpenChange={(next) => !next && setRemoving(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{fill(tx("Delete {name}?"), { name: removing?.username ?? "" })}</AlertDialogTitle>
            <AlertDialogDescription>{tx("The account and all its data are removed. This cannot be undone.")}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{tx("Cancel")}</AlertDialogCancel>
            <AlertDialogAction className="bg-danger hover:bg-danger/80" onClick={() => removing && remove.mutate(removing.id)}>
              {tx("Delete")}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
