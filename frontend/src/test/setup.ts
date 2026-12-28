import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";

beforeEach(() => {
  // A test that forgets to answer a request fails instead of using the network.
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) => Promise.reject(new Error(`unexpected fetch: ${url}`))),
  );
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  localStorage.clear();
  sessionStorage.clear();
});
