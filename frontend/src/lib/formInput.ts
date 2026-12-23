/** What the hand-entry forms read: German typing uses a decimal comma, and "today" is the local day. */
export const comma = (s: string) => s.trim().replace(",", ".");
export const decimal = (s: string) => Number(comma(s));
export const today = () => {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 10);
};
