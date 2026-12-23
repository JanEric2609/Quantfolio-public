import { useUiStore } from "./store";

/**
 * What the hand-entry forms read. German typing uses a decimal comma and a thousands dot
 * ("1.500,50", and "1.500" on the German screen means fifteen hundred). "today" is the local day.
 */
export const comma = (s: string) => {
  const text = s.trim();
  const grouped = /^[1-9]\d{0,2}(\.\d{3})+$/;
  const [whole, ...rest] = text.split(",");
  const german = rest.length === 1 ? grouped.test(whole) : useUiStore.getState().lang === "de" && grouped.test(text);
  return (german ? text.replace(/\./g, "") : text).replace(",", ".");
};
export const decimal = (s: string) => Number(comma(s));
export const today = () => {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 10);
};
