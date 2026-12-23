import { useState } from "react";
import { useT } from "../../lib/i18n";
import { Button } from "../../components/ui/button";
import { usePasskeyRegister } from "../settings/components/usePasskeyRegister";
import { passkeysSupported, usePasskeys } from "./FamilyPasskeys";

const KEY = "passkey-offer-dismissed";
const MAX_SHOWN = 2;

/** One-tap offer after sign-in. Skippable, shown at most twice, never when a passkey exists or the browser has none. */
export function PasskeyOffer() {
  const { t } = useT();
  const keys = usePasskeys();
  const [count, setCount] = useState(() => Number(window.localStorage.getItem(KEY) ?? "0"));
  const [hidden, setHidden] = useState(false);
  const add = usePasskeyRegister(t("pkThisDevice"), { ok: t("pkOk"), fail: t("pkFail") });
  if (!passkeysSupported() || !keys.isSuccess || keys.data.length > 0 || count >= MAX_SHOWN || hidden) return null;
  const dismiss = () => {
    window.localStorage.setItem(KEY, String(count + 1));
    setCount(count + 1);
    setHidden(true);
  };
  return (
    <section aria-label={t("pkTitle")} className="mx-auto mt-4 max-w-5xl rounded-lg border border-border bg-surface p-4">
      <h2 className="font-display text-lg font-semibold">{t("pkTitle")}</h2>
      <p className="mt-1 text-text-secondary">{t("pkText")}</p>
      <div className="mt-3 flex gap-3">
        <Button onClick={() => add.mutate()} disabled={add.isPending}>{t("pkSetUp")}</Button>
        <Button variant="outline" onClick={dismiss}>{t("pkLater")}</Button>
      </div>
    </section>
  );
}
