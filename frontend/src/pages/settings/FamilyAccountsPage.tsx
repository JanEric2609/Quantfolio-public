import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type FamilyAccount } from "../../lib/api";
import { Button } from "../../components/ui/button";
import { Input } from "../../components/ui/input";

/** The owner adds, resets and removes family accounts (simple interface, own data, own language). */
export function FamilyAccountsPage() {
  const queryClient = useQueryClient();
  const accounts = useQuery({ queryKey: ["family-accounts"], queryFn: () => api<FamilyAccount[]>("/api/family/users") });
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [language, setLanguage] = useState("de");
  const [message, setMessage] = useState<string | null>(null);

  const refresh = () => queryClient.invalidateQueries({ queryKey: ["family-accounts"] });
  const create = useMutation({
    mutationFn: () => api("/api/family/users", { method: "POST", body: JSON.stringify({ username, password, language }) }),
    onSuccess: async () => {
      setUsername("");
      setPassword("");
      setMessage("Account created. Give them the username and password; they set up the rest at first sign-in.");
      await refresh();
    },
    onError: (error: Error) => setMessage(error.message),
  });
  const reset = useMutation({
    mutationFn: ({ id, pw }: { id: string; pw: string }) =>
      api(`/api/family/users/${id}/password`, { method: "POST", body: JSON.stringify({ password: pw }) }),
    onSuccess: () => setMessage("Password changed. They are signed out everywhere."),
    onError: (error: Error) => setMessage(error.message),
  });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/api/family/users/${id}`, { method: "DELETE" }),
    onSuccess: refresh,
    onError: (error: Error) => setMessage(error.message),
  });

  return (
    <div className="space-y-6">
      <header className="space-y-1">
        <h2 className="font-display text-2xl font-semibold text-text-primary">Family accounts</h2>
        <p className="text-sm text-text-secondary">
          A simple view with its own holdings, German or English. They never see your data or your settings.
        </p>
      </header>

      <ul className="divide-y divide-border rounded-lg border border-border bg-surface">
        {(accounts.data ?? []).length === 0 && <li className="p-4 text-sm text-text-secondary">No family accounts yet.</li>}
        {accounts.data?.map((a) => (
          <li key={a.id} className="flex flex-wrap items-center justify-between gap-3 p-4">
            <span>
              <span className="font-medium">{a.username}</span>{" "}
              <span className="text-sm text-text-secondary">{a.language.toUpperCase()} · {a.onboarded ? "set up" : "not signed in yet"}</span>
            </span>
            <span className="flex gap-2">
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  const pw = window.prompt(`New password for ${a.username} (at least 8 characters)`);
                  if (pw && pw.length >= 8) reset.mutate({ id: a.id, pw });
                }}
              >
                Reset password
              </Button>
              <Button
                variant="destructive"
                size="sm"
                onClick={() => {
                  if (window.confirm(`Delete ${a.username} and all their data? This cannot be undone.`)) remove.mutate(a.id);
                }}
              >
                Delete
              </Button>
            </span>
          </li>
        ))}
      </ul>

      <form
        className="grid gap-4 rounded-lg border border-border bg-surface p-4 sm:grid-cols-2"
        onSubmit={(event) => {
          event.preventDefault();
          create.mutate();
        }}
      >
        <label className="space-y-1 text-sm">
          Username
          <Input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="off" />
        </label>
        <label className="space-y-1 text-sm">
          Password (at least 8 characters)
          <Input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" />
        </label>
        <label className="space-y-1 text-sm">
          Language
          <select value={language} onChange={(e) => setLanguage(e.target.value)} className="h-10 w-full rounded-md border border-border bg-surface px-3">
            <option value="de">Deutsch</option>
            <option value="en">English</option>
          </select>
        </label>
        <div className="flex items-end">
          <Button type="submit" disabled={username.trim().length < 2 || password.length < 8 || create.isPending}>
            Create account
          </Button>
        </div>
      </form>
      {message && <p role="status" className="text-sm text-text-secondary">{message}</p>}
    </div>
  );
}
