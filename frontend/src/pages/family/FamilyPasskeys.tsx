import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "../../lib/api";
import { useT } from "../../lib/i18n";
import { Button } from "../../components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "../../components/ui/card";
import { usePasskeyRegister } from "../settings/components/usePasskeyRegister";

type Key = { id: string; name: string; created_at: string };

export const passkeysSupported = () => typeof window !== "undefined" && !!window.PublicKeyCredential;

export function usePasskeys() {
  return useQuery({ queryKey: ["passkeys"], queryFn: () => api<Key[]>("/api/auth/passkey/credentials"), retry: false });
}

/** Plain-language passkey list for family accounts: add this device, remove one, nudge to add a second. */
export function FamilyPasskeys() {
  const { t, lang } = useT();
  const queryClient = useQueryClient();
  const keys = usePasskeys();
  const add = usePasskeyRegister(`${t("pkDevice")} ${new Date().toLocaleDateString(lang)}`, { ok: t("pkOk"), fail: t("pkFail") });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/api/auth/passkey/credentials/${encodeURIComponent(id)}`, { method: "DELETE" }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["passkeys"] }),
    onError: () => toast.error(t("pkRemoveFail")),
  });
  if (!passkeysSupported()) return null;
  const list = keys.data ?? [];
  return (
    <Card>
      <CardHeader><CardTitle as="h2">{t("pkTitle")}</CardTitle></CardHeader>
      <CardContent className="space-y-3">
        <p className="text-text-secondary">{t("pkText")}</p>
        {list.length === 0 && <p>{t("pkNone")}</p>}
        <ul className="divide-y divide-border">
          {list.map((k) => (
            <li key={k.id} className="flex items-center justify-between gap-3 py-2">
              <span>{k.name} · {new Date(k.created_at).toLocaleDateString(lang)}</span>
              <Button variant="outline" size="sm" onClick={() => remove.mutate(k.id)}>{t("pkRemove")}</Button>
            </li>
          ))}
        </ul>
        {list.length === 1 && <p className="text-sm text-text-secondary">{t("pkSecond")}</p>}
        <Button onClick={() => add.mutate()} disabled={add.isPending}>{t("pkAdd")}</Button>
      </CardContent>
    </Card>
  );
}
