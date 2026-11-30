/** The page's first headlines plus older ones loaded on request, each title once, in order. */
export function mergeHeadlines<T extends { title: string }>(first: T[], older: T[]): T[] {
  const seen = new Set<string>();
  return [...first, ...older].filter((n) => {
    if (seen.has(n.title)) return false;
    seen.add(n.title);
    return true;
  });
}
