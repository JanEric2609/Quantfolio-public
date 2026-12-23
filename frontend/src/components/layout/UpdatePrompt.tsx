import { useEffect } from "react";
import { toast } from "sonner";
import { useRegisterSW } from "virtual:pwa-register/react";
import { useTx } from "../../lib/pageText";

/** How often an open app asks the server whether a new version exists. */
export const UPDATE_CHECK_MS = 60 * 60 * 1000;

let checkTimer: ReturnType<typeof setInterval> | undefined;

/** One hourly check at most, even if the root remounts; offline or failing checks are skipped quietly. */
function scheduleChecks(registration: { update: () => Promise<unknown> }) {
  if (checkTimer) clearInterval(checkTimer);
  checkTimer = setInterval(() => {
    if (typeof navigator !== "undefined" && navigator.onLine === false) return;
    registration.update().catch(() => undefined);
  }, UPDATE_CHECK_MS);
}

/**
 * "A new version is ready": the service worker downloads the new build in the background and waits; this toast
 * lets the person switch when it suits them (one tap, no reloading twice). Renders nothing itself.
 */
export function UpdatePrompt() {
  const tx = useTx();
  const {
    needRefresh: [needRefresh],
    updateServiceWorker,
  } = useRegisterSW({
    onRegisteredSW(_url, registration) {
      if (registration) scheduleChecks(registration);
    },
  });

  useEffect(() => {
    if (!needRefresh) return;
    const id = toast(tx("A new version is ready"), {
      // Bottom right so it never covers the header controls.
      position: "bottom-right",
      duration: Infinity,
      action: { label: tx("Reload"), onClick: () => void updateServiceWorker(true) },
    });
    return () => {
      toast.dismiss(id);
    };
  }, [needRefresh, updateServiceWorker]); // eslint-disable-line react-hooks/exhaustive-deps

  return null;
}
