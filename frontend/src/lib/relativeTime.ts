import { formatDistanceToNowStrict } from "date-fns";
import { de } from "date-fns/locale/de";
import { useUiStore } from "./store";

/** "3 hours ago" for an ISO timestamp; empty when there is none or it does not parse. */
export function timeAgo(iso?: string | null): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return formatDistanceToNowStrict(date, { addSuffix: true, locale: useUiStore.getState().lang === "de" ? de : undefined });
}
