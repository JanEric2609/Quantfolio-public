import type { Lang } from "./i18n";

/** A language picked before signing in, kept until the account has taken it over. */
const KEY = "quantfolio:langPicked";

export function rememberPickedLanguage(lang: Lang): void {
  try {
    sessionStorage.setItem(KEY, lang);
  } catch {
    // Storage blocked: the account's language applies after sign-in.
  }
}

export function pickedLanguage(): Lang | null {
  try {
    const value = sessionStorage.getItem(KEY);
    return value === "de" || value === "en" ? value : null;
  } catch {
    return null;
  }
}

export function forgetPickedLanguage(): void {
  try {
    sessionStorage.removeItem(KEY);
  } catch {
    // Storage blocked: nothing was stored either.
  }
}
