import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { EditInvoiceDialog } from "./AddInvoiceDialog";

describe("EditInvoiceDialog", () => {
  it("opens with the saved values and saves the corrected amount, keeping the paid flag", async () => {
    const onSave = vi.fn();
    render(<EditInvoiceDialog invoice={{ id: "i1", issuer: "Stadtwerke", amount: "80.00", currency: "EUR", due_date: "2026-12-30", notes: "", paid: true }} onSave={onSave} />);
    await userEvent.click(screen.getByRole("button", { name: "Edit" }));
    expect(screen.getByLabelText("Issuer")).toHaveValue("Stadtwerke");
    const amount = screen.getByLabelText("Amount");
    await userEvent.clear(amount);
    await userEvent.type(amount, "92.5");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(onSave).toHaveBeenCalledWith("i1", { issuer: "Stadtwerke", amount: "92.5", currency: "EUR", due_date: "2026-12-30", notes: "", paid: true });
  });

  it("will not save an empty issuer", async () => {
    render(<EditInvoiceDialog invoice={{ id: "i1", issuer: "A", amount: "5", currency: "EUR", due_date: "", notes: "", paid: false }} onSave={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: "Edit" }));
    await userEvent.clear(screen.getByLabelText("Issuer"));
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  });
});
