import { Loader2 } from "lucide-react";
import { Button } from "../../../components/ui/button";
import { useTx, fill } from "../../../lib/pageText";

export function SaveBar({
  changes,
  errors,
  saving,
  onSave,
  onDiscard,
}: {
  changes: number;
  errors: number;
  saving: boolean;
  onSave: () => void;
  onDiscard: () => void;
}) {
  const tx = useTx();
  if (!changes) return null;
  return (
    <div
      role="region"
      aria-label={tx("Unsaved changes")}
      className="sticky bottom-4 z-20 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border-strong bg-surface-2/95 px-4 py-3 shadow-lg backdrop-blur animate-in fade-in slide-in-from-bottom-2"
    >
      <p className="text-sm text-text-primary">
        <span className="font-medium">{fill(tx(changes === 1 ? "{n} unsaved change" : "{n} unsaved changes"), { n: changes })}</span>
        {errors ? (
          <span className="text-danger">{" "}{fill(tx(errors === 1 ? "· fix {n} field first" : "· fix {n} fields first"), { n: errors })}</span>
        ) : null}
      </p>
      <div className="flex items-center gap-2">
        <Button type="button" variant="ghost" onClick={onDiscard} disabled={saving}>
          {tx("Discard")}
        </Button>
        <Button type="button" onClick={onSave} disabled={saving}>
          {saving ? <Loader2 className="mr-2 h-4 w-4 animate-spin" aria-hidden="true" /> : null}
          {tx("Save changes")}
        </Button>
      </div>
    </div>
  );
}
