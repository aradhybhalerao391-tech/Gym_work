import React from "react";
import { describe, expect, it, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { axe } from "vitest-axe";
import { Button, ChartFrame, DataTable, Dialog, Field, Input, StatusBadge } from "./index";

describe("@royal-gym/ui primitives", () => {
  it("renders StatusBadge with explicit text labels for verified vs self-reported", () => {
    render(
      <div>
        <StatusBadge status="VERIFIED" />
        <StatusBadge status="SELF_REPORTED" />
      </div>,
    );
    expect(screen.getByText("Verified")).toBeInTheDocument();
    expect(screen.getByText("Self-reported")).toBeInTheDocument();
  });

  it("renders accessible Field + Input and passes axe", async () => {
    const { container } = render(
      <Field label="Phone number" htmlFor="phone" hint="10-digit Indian mobile" error="Invalid phone">
        <Input id="phone" aria-describedby="phone-error" defaultValue="9876543210" />
      </Field>,
    );
    expect(screen.getByLabelText("Phone number")).toHaveValue("9876543210");
    expect(screen.getByRole("alert")).toHaveTextContent("Invalid phone");
    const results = await axe(container);
    expect(results.violations).toHaveLength(0);
  });

  it("toggles ChartFrame between visual and accessible table mode", () => {
    render(
      <ChartFrame
        title="Verified Visits"
        unit="visits"
        tableHeaders={["Day", "Verified"]}
        tableRows={[["Mon", "18"], ["Tue", "24"]]}
      >
        <div data-testid="chart-visual">Chart</div>
      </ChartFrame>,
    );
    expect(screen.getByTestId("chart-visual")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /table/i }));
    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getByText("24")).toBeInTheDocument();
  });

  it("renders DataTable sorting and row click", () => {
    const onRow = vi.fn();
    render(
      <DataTable
        caption="Members"
        rows={[
          { id: "1", name: "Aarav", visits: 12 },
          { id: "2", name: "Vikram", visits: 4 },
        ]}
        rowKey={(r) => r.id}
        onRowClick={onRow}
        columns={[
          { key: "name", header: "Name", sortable: true, sortValue: (r) => r.name, render: (r) => r.name },
          { key: "visits", header: "Visits", align: "right", sortable: true, sortValue: (r) => r.visits, render: (r) => r.visits },
        ]}
      />,
    );
    fireEvent.click(screen.getByText("Aarav"));
    expect(onRow).toHaveBeenCalledWith({ id: "1", name: "Aarav", visits: 12 });
  });

  it("closes Dialog on Escape", () => {
    const onClose = vi.fn();
    render(
      <Dialog open={true} onClose={onClose} title="Confirm action">
        <Button>Submit</Button>
      </Dialog>,
    );
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
