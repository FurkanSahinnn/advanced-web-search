import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { cliWith, settingsWith } from "../test/fixtures";
import { api } from "./api";
import { SettingsProvider, useDraft, useSettings } from "./settings-store";
import type { SettingsOut } from "./types";

const ready = cliWith({ id: "claude" });

beforeEach(() => {
  vi.spyOn(api, "getSettings").mockResolvedValue(settingsWith());
  vi.spyOn(api, "getCliProviders").mockResolvedValue([ready]);
});

async function store() {
  const hook = renderHook(
    () => {
      const s = useSettings();
      const draft = useDraft("research", {
        depth: s.settings?.depth ?? "quick",
        require_approval: s.settings?.require_approval ?? false,
      });
      return { ...s, draft };
    },
    { wrapper: SettingsProvider },
  );
  await waitFor(() => expect(hook.result.current.settings).not.toBeNull());
  return hook;
}

describe("settings", () => {
  it("keeps the last write when an older answer arrives later", async () => {
    const { result } = await store();
    const answers: ((s: SettingsOut) => void)[] = [];
    vi.spyOn(api, "patchSettings").mockImplementation(
      () => new Promise((resolve) => answers.push(resolve)),
    );
    let both: Promise<unknown>;
    act(() => {
      both = Promise.all([
        result.current.save({ depth: "deep" }),
        result.current.save({ depth: "exhaustive" }),
      ]);
    });
    // The second request must wait for the first one.
    await waitFor(() => expect(answers).toHaveLength(1));
    answers[0](settingsWith({ depth: "deep" }));
    await waitFor(() => expect(answers).toHaveLength(2));
    answers[1](settingsWith({ depth: "exhaustive" }));
    await act(async () => void (await both));
    expect(result.current.settings?.depth).toBe("exhaustive");
  });

  it("a failed save rejects and changes nothing", async () => {
    const { result } = await store();
    vi.spyOn(api, "patchSettings").mockRejectedValue(new Error("422"));
    await act(async () => {
      await expect(result.current.save({ depth: "deep" })).rejects.toThrow("422");
    });
    expect(result.current.settings?.depth).toBe("quick");
  });

  it("reports a failed load and recovers on reload", async () => {
    vi.spyOn(api, "getSettings").mockRejectedValueOnce(new Error("down"));
    const { result } = renderHook(() => useSettings(), {
      wrapper: SettingsProvider,
    });
    await waitFor(() => expect(result.current.loadError).toBeTruthy());
    await act(() => result.current.reload());
    expect(result.current.loadError).toBeNull();
    expect(result.current.settings).not.toBeNull();
  });

  it("asks again while the server is still checking the CLIs", async () => {
    vi.useFakeTimers();
    vi.spyOn(api, "getCliProviders")
      .mockResolvedValueOnce([cliWith({ id: "claude", state: "checking" })])
      .mockResolvedValue([ready]);
    const { result } = renderHook(() => useSettings(), {
      wrapper: SettingsProvider,
    });
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(result.current.clis?.[0].state).toBe("checking");
    await act(() => vi.advanceTimersByTimeAsync(2000));
    expect(result.current.clis?.[0].state).toBe("ready");
    await act(() => vi.advanceTimersByTimeAsync(10_000));
    expect(api.getCliProviders).toHaveBeenCalledTimes(2);
  });

  it("survives a server without CLI support", async () => {
    vi.spyOn(api, "getCliProviders").mockRejectedValue(new Error("Not Found"));
    const { result } = await store();
    await waitFor(() => expect(result.current.clisError).toBeTruthy());
    expect(result.current.clis).toBeNull();
  });
});

describe("drafts", () => {
  it("keeps only what differs from the saved values", async () => {
    const { result } = await store();
    act(() => result.current.draft.set({ depth: "deep" }));
    expect(result.current.draft.changes).toEqual({ depth: "deep" });
    act(() => result.current.draft.set({ depth: "quick" }));
    expect(result.current.draft.dirty).toBe(false);
    expect(result.current.drafts).toEqual({});
  });

  it("survives a refresh, which updates the untouched fields", async () => {
    const { result } = await store();
    act(() => result.current.draft.set({ depth: "deep" }));
    vi.spyOn(api, "getSettings").mockResolvedValue(
      settingsWith({ depth: "standard", require_approval: true }),
    );
    await act(() => result.current.reload());
    expect(result.current.draft.value).toEqual({
      depth: "deep",
      require_approval: true,
    });
  });

  it("clearing what was sent keeps edits made while saving", async () => {
    const { result } = await store();
    act(() => result.current.draft.set({ depth: "deep", require_approval: true }));
    const sent = result.current.draft.changes;
    act(() => result.current.draft.set({ depth: "standard" }));
    act(() => result.current.draft.clear(sent));
    expect(result.current.draft.changes).toEqual({ depth: "standard" });
  });
});
