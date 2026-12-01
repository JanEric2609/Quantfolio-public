const BENIGN_SKIP_PREFIXES = [
  "below minimum ticket",
  "unfundable",
  "target weight already met",
  "nothing held to sell",
  "sell target",
  "sell cap exhausted",
];

/** Every skip is a too-small drift, an unfundable buy, an already-met target or a deferred sell: nothing to act on. */
export function skippedAreTooSmall(skipped: { reason: string }[]): boolean {
  return skipped.every((s) => BENIGN_SKIP_PREFIXES.some((p) => s.reason.startsWith(p)));
}
