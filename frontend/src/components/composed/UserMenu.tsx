import { Button } from "../ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger } from "../ui/dropdown-menu";
import { useUiStore } from "../../lib/store";
import { api } from "../../lib/api";
import { useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { clearApiCache } from "../../lib/pwa";
import { useTx } from "../../lib/pageText";

export function UserMenu() {
  const tx = useTx();
  const density = useUiStore((s) => s.density);
  const setDensity = useUiStore((s) => s.setDensity);
  const textSize = useUiStore((s) => s.textSize);
  const setTextSize = useUiStore((s) => s.setTextSize);
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const handleLogout = async () => {
    try { await api("/api/auth/logout", { method: "POST" }); } catch { /* ignore */ }
    await clearApiCache();
    // The next person to sign in on this device must not see cached figures.
    queryClient.clear();
    navigate("/login");
  };

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" size="icon" aria-label={tx("User menu")} className="h-11 w-11 rounded-full bg-surface-2 font-display text-text-primary sm:h-8 sm:w-8">
          U
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-48">
        <DropdownMenuLabel className="text-sm text-text-secondary">{tx("User")}</DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuLabel className="text-xs">{tx("Density")}</DropdownMenuLabel>
        <DropdownMenuItem onClick={() => setDensity("compact")} className={density === "compact" ? "bg-surface-2" : ""}>{tx("Compact")}</DropdownMenuItem>
        <DropdownMenuItem onClick={() => setDensity("comfortable")} className={density === "comfortable" ? "bg-surface-2" : ""}>{tx("Comfortable")}</DropdownMenuItem>
        <DropdownMenuLabel className="text-xs">{tx("Text size")}</DropdownMenuLabel>
        <DropdownMenuItem onClick={() => setTextSize("normal")} className={textSize === "normal" ? "bg-surface-2" : ""}>Normal</DropdownMenuItem>
        <DropdownMenuItem onClick={() => setTextSize("large")} className={textSize === "large" ? "bg-surface-2" : ""}>{tx("Larger")}</DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuItem onClick={() => navigate("/settings")}>{tx("Settings")}</DropdownMenuItem>
        <DropdownMenuItem onClick={handleLogout} className="text-danger">{tx("Logout")}</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
