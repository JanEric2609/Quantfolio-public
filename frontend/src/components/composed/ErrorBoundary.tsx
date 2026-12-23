import { useEffect } from "react";
import { useRouteError } from "react-router-dom";
import { reportError } from "../../lib/errorReporting";
import { ErrorState } from "./ErrorState";
import { useTx } from "../../lib/pageText";

export function RouteErrorBoundary() {
  const tx = useTx();
  const error = useRouteError();
  const errorMessage = error instanceof Error ? error.message : "An unexpected error occurred";

  useEffect(() => {
    reportError(error, "page crashed");
  }, [error]);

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
