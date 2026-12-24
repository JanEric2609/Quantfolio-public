import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { SettingsConnection, SettingsPayload } from "../../../lib/api";
import { ConnectionDrawer } from "./ConnectionDrawer";

const connection = {
  id: "dkb", label: "DKB", description: "", secret: "dkb", secret_label: "PIN", settings: [],
  meta_fields: [{ key: "username", label: "Login name" }],
} as unknown as SettingsConnection;

/** What GET /api/settings returns: a new object each time, because the worker's heartbeat in it moves. */
const settings = () => ({ settings: { dkb_username: "" }, integrations: {} }) as unknown as SettingsPayload;

describe("ConnectionDrawer", () => {
  it("keeps a typed login when the settings reload behind it", async () => {
    const client = new QueryClient();
    const drawer = () => (
      <QueryClientProvider client={client}>
        <ConnectionDrawer connection={connection} catalog={{}} values={settings()} open onOpenChange={() => {}} />
      </QueryClientProvider>
    );
    const { rerender } = render(drawer());
    await userEvent.type(screen.getByLabelText("Login name"), "someone");
    rerender(drawer());
    expect(screen.getByLabelText("Login name")).toHaveValue("someone");
  });
});
