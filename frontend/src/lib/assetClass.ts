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
