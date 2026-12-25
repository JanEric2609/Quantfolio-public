import { useEffect } from "react";
import { useRouteError } from "react-router-dom";
import { reportError } from "../../lib/errorReporting";
import { claimStaleBuildReload } from "../../lib/staleBuild";
import { ErrorState } from "./ErrorState";
import { useTx } from "../../lib/pageText";

export function RouteErrorBoundary() {
  const tx = useTx();
  const error = useRouteError();
  const errorMessage = error instanceof Error ? error.message : "An unexpected error occurred";

  const reloading = claimStaleBuildReload(error);

  useEffect(() => {
    if (reloading) window.location.reload();
    else reportError(error, "page crashed");
  }, [error, reloading]);

  if (reloading) return null;

  return (
    <div className="p-6">
      <ErrorState
        title={tx("Something went wrong")}
        body={errorMessage}
        onRetry={() => window.location.reload()}
      />
    </div>
  );
}
