import { useState } from "react";
import { cn } from "../../lib/utils";
import { useTx } from "../../lib/pageText";

/**
 * Long prose (an LLM thesis, a rationale) shown as two lines with a "More" toggle,
 * so a table row or card stays scannable and the full text is one click away.
 * Short text renders as is, with no toggle.
 */
export function ClampText({
  text, lines = 2, className, threshold = 140,
}: {
  text: string | null | undefined;
  lines?: number;
  className?: string;
  /** Characters under which the text is never clamped. */
  threshold?: number;
}) {
  const tx = useTx();
  const [open, setOpen] = useState(false);
  const value = (text ?? "").trim();
  if (!value) return <span className={className}>—</span>;
  const long = value.length > threshold;
  return (
    <span className={cn("block", className)}>
      <span
        className={cn("block whitespace-pre-line", long && !open && "overflow-hidden")}
        style={long && !open ? { display: "-webkit-box", WebkitLineClamp: lines, WebkitBoxOrient: "vertical" } : undefined}
      >
        {value}
      </span>
      {long && (
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          aria-expanded={open}
          className="mt-0.5 text-xs text-accent hover:underline"
        >
          {open ? tx("Less") : tx("More")}
        </button>
      )}
    </span>
  );
}
