import { ToggleGroup, ToggleGroupItem } from "../ui/toggle-group";
import { useUiStore } from "../../lib/store";
import { useTx } from "../../lib/pageText";

export function DensityToggle() {
  const tx = useTx();
  const density = useUiStore((s) => s.density);
  const setDensity = useUiStore((s) => s.setDensity);
  return (
    <ToggleGroup type="single" value={density} onValueChange={(v) => v && setDensity(v as "compact" | "comfortable")} className="gap-0 rounded-md border border-border p-0.5">
      <ToggleGroupItem value="compact" aria-label={tx("Compact density")} className="text-xs">{tx("Compact")}</ToggleGroupItem>
      <ToggleGroupItem value="comfortable" aria-label={tx("Comfortable density")} className="text-xs">{tx("Comfortable")}</ToggleGroupItem>
    </ToggleGroup>
  );
}
