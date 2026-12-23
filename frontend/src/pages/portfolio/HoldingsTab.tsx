import { useQuery } from "@tanstack/react-query";
import { api, type WealthSummary } from "../../lib/api";
import { FundFees } from "../../components/portfolio/FundFees";
import { AddHoldingDialog } from "./components/AddHoldingDialog";
import { DerivativesCard } from "./components/DerivativesCard";
import { HoldingsTable } from "./components/HoldingsTable";

export function HoldingsTab() {
  const wealth = useQuery({ queryKey: ["wealth"], queryFn: () => api<WealthSummary>("/api/portfolio/wealth") });
  return (
    <div className="space-y-4">
      <HoldingsTable rightSlot={<AddHoldingDialog />} />
      <FundFees positions={wealth.data?.positions ?? []} />
      <DerivativesCard />
    </div>
  );
}
