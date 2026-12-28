import { useEffect, useState } from "react";
import { api, ApiError } from "./api";
import type { VersionInfo } from "./types";

/**
 * Loads something an older backend may not have. Null while loading and when it
 * is missing, so the interface can leave the feature out. The last value stays
 * while a new `key` loads. A null `key` loads nothing.
 */
export function useOptional<V>(
  key: string | null,
  load: () => Promise<V>,
): V | null {
  const [value, setValue] = useState<V | null>(null);
  useEffect(() => {
    if (key === null) {
      setValue(null);
      return;
    }
    let active = true;
    load().then(
      (v) => active && setValue(v),
      () => active && setValue(null),
    );
    return () => {
      active = false;
    };
    // `key` stands for everything `load` depends on.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return value;
}

let version: Promise<VersionInfo | null> | null = null;

/** The version of the backend; asked once per page load. */
export function loadVersion(): Promise<VersionInfo | null> {
  version ??= api.version().catch((e) => {
    // Only a clear "no such thing" is worth remembering.
    if (!(e instanceof ApiError && e.status === 404)) version = null;
    return null;
  });
  return version;
}

/**
 * Whether the backend knows search scope and second opinions. One that does not
 * would ignore them silently when a run starts. All of it came with /version.
 */
export function useHasRunExtras(): boolean {
  return useOptional("version", loadVersion) !== null;
}
