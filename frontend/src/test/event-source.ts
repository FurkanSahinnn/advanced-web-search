import { act } from "@testing-library/react";
import { vi } from "vitest";
import type { ResearchEvent } from "../lib/types";

/** Stands in for EventSource; the test decides what the server sends. */
export class FakeEventSource {
  static all: FakeEventSource[] = [];
  static get last() {
    return this.all[this.all.length - 1];
  }
  static install() {
    this.all = [];
    vi.stubGlobal("EventSource", this);
  }

  onopen: (() => void) | null = null;
  onmessage: ((e: { data: string }) => void) | null = null;
  onerror: (() => void) | null = null;
  closed = false;

  constructor(readonly url: string) {
    FakeEventSource.all.push(this);
  }
  close() {
    this.closed = true;
  }

  get after(): string | null {
    return new URL(this.url, "http://x").searchParams.get("after");
  }
  /** Delivers events and lets the next animation frame show them. */
  send(...events: ResearchEvent[]) {
    act(() => {
      this.onopen?.();
      for (const e of events) this.onmessage?.({ data: JSON.stringify(e) });
      vi.advanceTimersByTime(20);
    });
  }
  fail() {
    act(() => {
      this.onerror?.();
      vi.advanceTimersByTime(20);
    });
  }
}
