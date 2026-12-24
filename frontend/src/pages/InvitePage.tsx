import { rememberPickedLanguage } from "../lib/langChoice";
import { useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import { clearApiCache } from "../lib/pwa";
import { useUiStore } from "../lib/store";
import { translate, type Lang } from "../lib/i18n";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { Card, CardContent, CardHeader, CardTitle } from "../components/ui/card";
import { useTx } from "../lib/pageText";

type InviteCheck = { valid: boolean; language: Lang };

/** Public page behind an invite link: the invited person picks username and password, nothing else. */
export function InvitePage() {
  const tx = useTx();
  // The token travels after "#", which browsers never send to a server, so it stays out of access logs.
  // "/invite/<token>" still works for links sent before.
  const { token: pathToken } = useParams();
  const { hash } = useLocation();
  const token = pathToken ?? hash.slice(1);
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const setStoreLang = useUiStore((s) => s.setLang);
  const check = useQuery({
    queryKey: ["invite", token],
    queryFn: () => api<InviteCheck>("/api/auth/invite/check", { method: "POST", body: JSON.stringify({ token }) }),
    retry: false,
  });
  const [lang, setLang] = useState<Lang | null>(null);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [visible, setVisible] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const active: Lang = lang ?? (check.data?.language === "en" ? "en" : "de");
  const t = (key: Parameters<typeof translate>[1]) => translate(active, key);

  const accept = useMutation({
    mutationFn: () =>
      api("/api/auth/invite/accept", { method: "POST", body: JSON.stringify({ token, username: username.trim(), password }) }),
    onSuccess: async () => {
      // Someone else may have been signed in on this device before.
      await clearApiCache();
      queryClient.clear();
      setStoreLang(active);
      if (lang) rememberPickedLanguage(lang);
      navigate("/family/welcome", { replace: true });
    },
    onError: (e: Error) => setError(/taken/i.test(e.message) ? t("invTaken") : /invite/i.test(e.message) ? t("invBad") : t("failed")),
  });

  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center gap-4 p-4">
      <div className="flex justify-end gap-2" role="group" aria-label={tx("Language")}>
        {(["de", "en"] as const).map((l) => (
          <Button key={l} size="sm" variant={active === l ? "default" : "outline"} onClick={() => {
            setLang(l);
            setStoreLang(l);
          }}>
            {l.toUpperCase()}
          </Button>
        ))}
      </div>
      <Card>
        <CardHeader>
          <CardTitle as="h1" className="text-2xl">{t("invTitle")}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          {check.isLoading && <p>{translate(active, "loading")}</p>}
          {check.isError && <p role="alert">{t("invBad")}</p>}
          {check.data && (
            <form
              className="space-y-4"
              onSubmit={(event) => {
                event.preventDefault();
                setError(null);
                accept.mutate();
              }}
            >
              <p className="text-text-secondary">{t("invText")}</p>
              <label className="block space-y-1 text-sm">
                {t("invUsername")}
                <Input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" autoFocus autoCapitalize="none" autoCorrect="off" spellCheck={false} />
              </label>
              <label className="block space-y-1 text-sm">
                {t("invPassword")}
                <span className="flex gap-2">
                  <Input
                    type={visible ? "text" : "password"}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    autoComplete="new-password"
                  />
                  <Button type="button" variant="outline" onClick={() => setVisible((v) => !v)} aria-pressed={visible}>
                    {visible ? t("invHide") : t("invShow")}
                  </Button>
                </span>
              </label>
              {error && <p role="alert" className="text-sm text-danger">{error}</p>}
              <Button type="submit" size="lg" className="w-full" disabled={username.trim().length < 2 || password.length < 8 || accept.isPending}>
                {t("invCreate")}
              </Button>
            </form>
          )}
          <p className="text-sm">
            <Link to="/login" className="inline-flex min-h-11 items-center underline">{t("invHave")}</Link>
          </p>
        </CardContent>
      </Card>
    </main>
  );
}
