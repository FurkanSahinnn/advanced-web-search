import { useState } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { NO_SCOPE } from "../lib/scope";
import type { ResearchScope } from "../lib/types";
import { RunScope, ScopeControls } from "./ScopeControls";

const onValid = vi.fn();
const latest = vi.fn();

function Harness() {
  const [scope, setScope] = useState<ResearchScope>(NO_SCOPE);
  latest(scope);
  return (
    <ScopeControls value={scope} onChange={setScope} onValidChange={onValid} />
  );
}

const field = (name: string) => screen.getByLabelText(name);
const scope = () => latest.mock.lastCall?.[0] as ResearchScope;

beforeEach(() => {
  onValid.mockClear();
  latest.mockClear();
  render(<Harness />);
  fireEvent.click(screen.getByRole("button", { name: /Search scope/ }));
});

describe("domains", () => {
  it("adds one with Enter, on leaving the field and by pasting several", () => {
    const only = field("Only these sites");
    fireEvent.change(only, { target: { value: "https://www.nih.gov/news" } });
    fireEvent.keyDown(only, { key: "Enter" });
    fireEvent.change(only, { target: { value: "who.int" } });
    fireEvent.blur(only);
    fireEvent.click(document.body);
    fireEvent.change(only, { target: { value: "a.com, b.com nih.gov " } });
    expect(scope().include_domains).toEqual(["nih.gov", "who.int", "a.com", "b.com"]);

    fireEvent.click(screen.getByRole("button", { name: "Remove who.int" }));
    expect(scope().include_domains).toEqual(["nih.gov", "a.com", "b.com"]);
  });

  it("keeps what is no domain in the field, says so and is not valid", () => {
    const without = field("Leave out these sites");
    fireEvent.change(without, { target: { value: "wikipedia" } });
    fireEvent.keyDown(without, { key: "Tab" });
    expect(screen.getByRole("alert").textContent).toContain("wikipedia");
    expect(scope().exclude_domains).toEqual([]);
    expect(onValid).toHaveBeenLastCalledWith(false);
    // The problem cannot be folded away.
    fireEvent.click(screen.getByRole("button", { name: /Search scope/ }));
    expect(field("Leave out these sites")).toBeTruthy();

    fireEvent.change(without, { target: { value: "" } });
    expect(onValid).toHaveBeenLastCalledWith(true);
  });

  it("refuses a site that is in the other list", () => {
    for (const label of ["Only these sites", "Leave out these sites"]) {
      fireEvent.change(field(label), { target: { value: "a.com" } });
      fireEvent.keyDown(field(label), { key: "Enter" });
    }
    expect(scope().exclude_domains).toEqual([]);
    expect(screen.getByRole("alert").textContent).toContain("other list");
  });
});

it("reports a reversed date range", () => {
  fireEvent.change(field("Published since"), { target: { value: "2024-05-01" } });
  fireEvent.change(field("Published until"), { target: { value: "2024-01-01" } });
  expect(screen.getByRole("alert")).toBeTruthy();
  expect(onValid).toHaveBeenLastCalledWith(false);
});

it("shows a run's limits, and nothing without any", () => {
  const { container, rerender } = render(<RunScope config={{}} />);
  expect(container.textContent).toBe("");
  rerender(<RunScope config={{ scope: { ...NO_SCOPE, kinds: ["web"] } }} />);
  expect(container.textContent).toContain("Web sources only");
});
