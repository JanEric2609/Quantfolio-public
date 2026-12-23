import { useEffect, useRef } from "react";
import { useQueryClient } from "@tanstack/react-query";
import type { FamilyPreferences } from "./api";
import { useSavePreferences } from "./i18n";
import { forgetPickedLanguage, pickedLanguage } from "./langChoice";
import { useUiStore } from "./store";

/**
 * Bring the screen and the account to one language after sign-in: a choice made on the
 * sign-in or invite page wins and is saved; an account without a choice takes this
 * device's language; otherwise the account wins, so every device opens the same way.
 */
export function useAccountLanguage(preferences: FamilyPreferences | undefined) {
  const setLang = useUiStore((s) => s.setLang);
  const save = useSavePreferences();
  // Server-composed text is in the language of the request that fetched it, so a switch refetches.
  const queryClient = useQueryClient();
  const lang = useUiStore((s) => s.lang);
  const shownLang = useRef(lang);
  useEffect(() => {
    if (shownLang.current === lang) return;
    shownLang.current = lang;
    // Cancel first: a request still on its first load would otherwise be reused, in the old language.
    void queryClient.cancelQueries().then(() => queryClient.invalidateQueries());
  }, [lang, queryClient]);
  const server = preferences?.language;
  const chosen = preferences?.language_set;
  useEffect(() => {
    if (server !== "de" && server !== "en") return;
    const picked = pickedLanguage();
    const local = picked ?? (chosen === false ? useUiStore.getState().lang : null);
    forgetPickedLanguage();
    if (!local) {
      setLang(server);
      return;
    }
    setLang(local);
    if (local !== server || chosen === false) void save({ language: local }).catch(() => undefined);
    // `save` is a new function every render; the account's answer is what should trigger this.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [server, chosen, setLang]);
}
