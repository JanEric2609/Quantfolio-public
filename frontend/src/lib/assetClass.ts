/** Labels of the server's asset classes (`foundation/asset_class.py`): what a holding invests in. */
const LABELS: Record<string, string> = {
  equities: "Shares",
  bonds: "Bonds",
  money_market: "Money market",
  cash: "Cash",
  commodities: "Commodities",
  crypto: "Crypto",
  real_estate: "Real estate",
  mixed: "Mixed funds",
  derivatives: "Derivatives",
  other: "Other",
};

export const assetClassLabel = (key: string) => LABELS[key] ?? key;

/** Labels of a holding's security type (the Portfolio Analysis report groups by it, not by asset class). */
const TYPE_LABELS: Record<string, string> = { etf: "ETF", stock: "Shares", fund: "Fund", bond: "Bonds", derivative: "Derivatives" };

export const securityTypeLabel = (key: string) => TYPE_LABELS[key.toLowerCase()] ?? assetClassLabel(key.toLowerCase());
