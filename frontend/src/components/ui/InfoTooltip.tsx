import { HelpCircle } from "lucide-react";
import { TapTooltip } from "../composed/TapTooltip";
import { useTx } from "../../lib/pageText";

interface Props {
  text: string;
  side?: "top" | "right" | "bottom" | "left";
}

export function InfoTooltip({ text, side = "top" }: Props) {
  const tx = useTx();
  return (
    <TapTooltip
      content={tx(text)}
      side={side}
      ariaLabel={tx("More info")}
      hitArea
      className="ml-1 inline-flex items-center text-text-muted hover:text-text-secondary"
      contentClassName="text-sm"
    >
      <HelpCircle className="h-3.5 w-3.5" aria-hidden />
    </TapTooltip>
  );
}
